"""Map2Lap's real server for the page's browser tests, with nothing real behind it: an AC folder, settings and build files of
its own in a temporary folder, small generated tracks, and stand-ins for all that would reach out of it (builds, AC, updates,
map data, the net). So a test can press Delete or Clear without any harm, and needs no track built on this machine.

    python ui/e2e/server.py         # prints "PORT <n>"; ends when its stdin closes (the test run ended)
"""
import json
import math
import os
from pathlib import Path
import queue
import shutil
import struct
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "src"))
os.chdir(REPO)

import generator  # noqa: E402
import furniture  # noqa: E402
import roadmesh  # noqa: E402
import server  # noqa: E402
import server_editor  # noqa: E402
from app import lobby, lobbydigest, lobbyfresh  # noqa: E402
from app import circuitlap, mapcache, official, materiallibrary, objectlibrary, mytracks, parkedmodels, settings, system, trackcode, trackedits, updater, version  # noqa: E402
from scenery import cars, treefx  # noqa: E402
from track import ailinestate, buildscenery, editorinfo, fastlane, kn5, make_track_folder, objectlist, obj_to_kn5, surfaceindex  # noqa: E402
from track.textures import dds_mipmaps  # noqa: E402

# Test an isolated UI build without replacing the live generator page's bundles.
if web_root := os.environ.get("MAP2LAP_TEST_WEB"):
    server.web_file.__defaults__ = (os.path.abspath(web_root),)

TMP = tempfile.mkdtemp(prefix="map2lap_e2e_")
AC = os.path.join(TMP, "ac")
IDENTITY = (1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0)
START = (-1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, -1.0, 0, 128.0, 0.0, -40.0, 1.0)    # (faces minus z: along the route)
TILE = 256.0
GRID = 16
ANCHOR = (42.9, 9.36)
BUILD_STEP_S = 0.3
build_thread = None
calls = []                  # what the page asked of the stand-ins
reports = []
mp_grid = {}
# The site's self-hosted lobbies: a stranger's lobby to join, and the one this installation hosts.
REMOTE = "5a1d2c3b-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
lobby_site = {}
release = {}                # the newest release version.latest answers
catalog = {"offline": False, "entries": [], "files": {}}     # the official tracks the site lists, their downloads
stopped = threading.Event()
ac_open = threading.Event()
lane_publish = threading.Event()
guide_reply = threading.Event()
TRACK_LOCK = threading.RLock()


def dds(*rows):
    """A DXT1 image of 4 x 4 blocks, a colour each, by rows: what the builds' textures are, in small."""
    def block(rgb):
        r, g, b = rgb
        colour = (r >> 3) << 11 | (g >> 2) << 5 | b >> 3
        return struct.pack("<HHI", colour, colour, 0)
    height, width = 4 * len(rows), 4 * len(rows[0])
    header = struct.pack("<4s7I44x2I4s20xI16x", b"DDS ", 124, 0x1007, height, width, 0, 0, 1, 32, 4, b"DXT1", 0x1000)
    return header + b"".join(block(c) for row in rows for c in row)


# The road's texture: four fields of the image, so a test can tell from a pixel's colour which part of it lies there. A field
# from the top left, as e2e/render.e2e.ts expects them: a mirrored or turned texture shows at once.
ROAD_FIELDS = (((200, 40, 40), (40, 200, 40)), ((40, 40, 200), (200, 200, 40)))


def material(name, texture, shader="ksPerPixel", alpha=0):
    props = [(k, v, (0, 0), (0, 0, 0), (0, 0, 0, 0)) for k, v in (("ksAmbient", 0.5), ("ksDiffuse", 0.5), ("ksAlphaRef", 0.5 if alpha else 0.0))]
    return kn5.Material(name, shader, 0, alpha, 0, props, [("txDiffuse", 0, texture)])


def mesh(name, mat, pos, normal, uv, indices):
    """A mesh node from its rows."""
    v = np.zeros(len(pos), kn5.VERTEX)
    v["pos"], v["normal"], v["uv"] = pos, normal, uv
    p = np.asarray(pos, float)
    center = tuple(((p.min(0) + p.max(0)) / 2).tolist())
    return kn5.Node(2, name, 1, cast_shadows=0, visible=1, transparent=0, vertices=v, indices=np.asarray(indices, "<u2"),
                    material=mat, lod_in=0.0, lod_out=100000.0, bs_center=center,
                    bs_radius=float(np.linalg.norm(p - center, axis=1).max()), renderable=1)


def ground(name, mat, x0, z0, size=TILE, y=0.0, grid=GRID, height=None):
    """A flat square from (x0, z0) on, its triangles facing up, as the ground's; grid: cells a side; height(z): how high, instead of y."""
    n, step = grid + 1, size / grid
    pos = [(x0 + i * step, height(z0 + j * step) if height else y, z0 + j * step) for j in range(n) for i in range(n)]
    uv = [(i / grid, -j / grid) for j in range(n) for i in range(n)]
    tri = []
    for j in range(grid):
        for i in range(grid):
            a, b, c, d = j * n + i, (j + 1) * n + i, j * n + i + 1, (j + 1) * n + i + 1
            tri += [a, b, c, c, b, d]
    return mesh(name, mat, pos, [(0, 1, 0)] * len(pos), uv, tri)


def downhill_hairpin():
    """A descending six-metre road with a semicircular right turn for the AI hint tools."""
    turn = np.linspace(0, math.pi, 25)
    path = np.array([(128, 0), (128, -60), *((144 - 16 * np.cos(t), -120 - 16 * np.sin(t)) for t in turn),
                     (160, -60), (160, 0)])
    metres = np.r_[0., np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
    tangent = np.gradient(path, axis=0)
    right = tangent[:, ::-1] * [-1, 1] / np.linalg.norm(tangent, axis=1)[:, None]
    positions = [(x, (40 - m) * .04, z) for p, r, m in zip(path, right, metres) for x, z in (p - 3*r, p + 3*r)]
    a = np.arange(0, len(positions)-2, 2)
    tris = np.r_[np.c_[a,a+1,a+2], np.c_[a+1,a+3,a+2]]
    road = mesh("1ROAD_ground_0_0", 0, positions, [(0,1,0)] * len(positions),
                [(x/TILE,z/TILE) for x, _, z in positions], tris.ravel())
    return road, path.tolist(), metres[-1]


def hill_at(z):
    """A hill of 3 m across the road, ahead of the start, as the smooth tool's tests want to take away."""
    return 3.0 * math.exp(-((z + 80.0) / 18.0) ** 2)


def tree_at(model, x, z, height):
    """A TreeFX tree of model standing at AC (x, 0, z), height m high, as wide as its model (treefx.placement). Pure."""
    H, W = treefx.size(model)
    return treefx.placement(model, (x, 0.0, z), 0.0, height, W / H)


RESET_TRIES, RESET_WAIT_S = 100, 0.05


def parked_car(number, mat):
    """A car of cars.py on the road ahead of the start, as make_obj and obj_to_kn5 leave it: three vertices a triangle, each
    triangle a second time turned round. (its mesh, its entry in the track's list.)"""
    placed = []
    p, uv, t = cars.build([[128.0, 40.0, 0.0, 90.0]], fill=[1.0], placed=placed)
    t = np.r_[t, t[:, ::-1]]
    corners = t.ravel()
    pos = np.c_[p[corners, 0], p[corners, 2], -p[corners, 1]]
    tex = np.c_[uv[corners, 0], -uv[corners, 1]]
    x, y, z, faces = placed[0]
    entry = {"kinds": ["car"], "at": [[x, z, -y]], "parents": [-1], "faces": [objectlist.pieces_of(0, faces, [[(number, faces * 2)]], True)]}
    return mesh("1WALL_cars_0_0", mat, pos, [(0, 1, 0)] * len(pos), tex, np.arange(len(pos))), entry


def box_faces(x0, x1, y0, y1, z0, z1):
    """The corners of a box's 12 triangles in AC's frame, each triangle's corners in turn."""
    c = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    quads = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    return [c[k] for q in quads for k in (q[0], q[1], q[2], q[0], q[2], q[3])]


def house_with_sign(number, mat):
    """A house ahead of the start with a sign on its front, one mesh as make_obj leaves it: each triangle a second time turned round,
    the sign's triangles in the fields of the road's texture that are not the house's. (its mesh, its entry in the track's list.)"""
    house, sign = box_faces(120.0, 136.0, 0.0, 12.0, -68.0, -58.0), box_faces(124.0, 132.0, 6.0, 9.0, -57.9, -57.7)
    front = house + sign
    back = [p for k in range(0, len(front), 3) for p in reversed(front[k:k + 3])]
    uv = [(0.25, 0.25)] * len(house) + [(0.75, 0.75)] * len(sign)
    tex = uv + [p for k in range(0, len(uv), 3) for p in reversed(uv[k:k + 3])]
    faces = len(house) // 3, len(sign) // 3
    nodes = [[(number, 2 * sum(faces))]]
    entry = {"kinds": ["house", "house sign"], "at": [[128.0, 0.0, -63.0], [128.0, 6.0, -57.8]], "parents": [-1, 0],
             "faces": [objectlist.pieces_of(0, faces[0], nodes, True), objectlist.pieces_of(faces[0], sum(faces), nodes, True)]}
    return mesh("1WALL_bld_fac_00_1_0_0", mat, front + back, [(0, 1, 0)] * len(tex), tex, np.arange(len(tex))), entry


def pole_with_wires(number, mat, two=False):
    """A pole beside the road ahead of the start, and a span of wires from it across the road, as a build leaves them; two: a pole at
    the span's other end too, which shares it. (its two meshes, its entry in the track's list.)"""
    pole = box_faces(119.8, 120.2, 0.0, 8.0, -60.2, -59.8)
    faces = len(pole) // 3
    front = pole + (box_faces(139.8, 140.2, 0.0, 8.0, -60.2, -59.8) if two else [])
    node = mesh("1WALL_props_0_0", mat, front + [p for k in range(0, len(front), 3) for p in reversed(front[k:k + 3])],
                [(0, 1, 0)] * (2 * len(front)), [(0.25, 0.25)] * (2 * len(front)), np.arange(2 * len(front)))
    line = np.array([(120.0 + 2.0 * k, 60.0, 8.0) for k in range(11)])      # (x east, y north, z up)
    p, t, uv = furniture.wire_mesh([line], (0.0, 0.0, 0.0))
    corners = t.ravel()
    wire = mesh("nocol_wire_wire_0_0", mat, np.c_[p[corners, 0], p[corners, 2], -p[corners, 1]], [(0, 1, 0)] * len(corners),
                np.c_[uv[corners, 0], -uv[corners, 1]], np.arange(len(corners)))
    nodes = [[(number, len(front) * 2 // 3)]]
    poles = [objectlist.pieces_of(0, faces, nodes, True)] + ([objectlist.pieces_of(faces, 2 * faces, nodes, True)] if two else [])
    span = f"t_0_0#{len(poles)}"
    entry = {"kinds": ["power pole"] * len(poles) + ["power line"], "sorts": ["pole"] * len(poles) + ["power line"],     # (the car's and the house's: as older lists, none)
             "at": [[120.0, 0.0, -60.0]] + ([[140.0, 0.0, -60.0]] if two else []) + [[130.0, 8.0, -60.0]], "parents": [-1] * (len(poles) + 1),
             "faces": [*poles, [[number + 1, 0, len(t)]]], "with": {str(k): [span] for k in range(len(poles))}}
    return [node, wire], entry


def make_track(*args, **kwargs):
    """A test build is indivisible, as real builds are; several intercepted mesh GETs can ask for it at once."""
    with TRACK_LOCK:
        return _make_track(*args, **kwargs)


def _make_track(name, title, files=True, built=None, track_version=None, north=42.902, with_trees=True, car=None, house=False, pole=False, hill=False, verge=False, grass=False, ground_material=None, ground_split=False, ground_materials=0, ground_brightness=None, tree_height=30.0, ground_specular=None, walls=False, tree_model='spruce', terrain_cell_m=2, parked_cars=True, tree_spacing_m=0, tree_positions=None, corridor_width=100, structure=None, roof_material=None, ground_quality="sd", circuit=None, ai_moves=False, margin_profile=False, margin_redraw=False, hairpin=False, timing_nodes=(), auto_stitch=False, generate_ai_line=True, infer_sidewalks=True):
    """A track of two ground tiles, a road along x = 128, trees on it and distant terrain behind, as a build leaves it.
    ground_specular: (ksSpecular, ksSpecularEXP) of its ground tiles, which then shine (else they have none).
    north: where its route ends (two tracks with the same route count as copies of one track: mytracks.listing). car: a parked
    car on it, "listed" in the track's list of objects or "older" without one. house: a house with a sign on it, listed. pole: a
    power pole with a span of wires, listed ("two": a pole at each end of the span, which they share). hill: the road tile on the
    2 m lattice of a real build, with a hill across it. with_trees: two CSP TreeFX trees as builds make them, in its list, its
    trees.txt and their models: trees#0 a spruce far off, trees#1 one tree_height m high on the road ahead of the start.
    circuit: the installed track settings for a circuit build."""
    root = os.path.join(AC, "content", "tracks", name)
    os.makedirs(os.path.join(root, "data"), exist_ok=True)
    textures = [("ground_0_0.dds", dds(*ROAD_FIELDS)), ("ground_-1_0.dds", dds(((60, 130, 50),))), ("ground_far.dds", dds(((80, 120, 90),)))]
    if ground_materials or ground_split:
        # A 256px source is 1 m/texel; the preview's four-texel average spans 4 m. The split-field checks sample at
        # least 3.5 m from the boundary (their 32px crop stays >2 m away), outside its bilinear filter footprint.
        # The ordinary 8px source makes 32 m texels: those same points are mixed, so they cannot test untouched ground.
        pixels = np.empty((256, 256, 3), np.uint8)
        for row in range(2):
            for col in range(2):
                pixels[row * 128:(row + 1) * 128, col * 128:(col + 1) * 128] = ROAD_FIELDS[row][col]
        textures[0] = ("ground_0_0.dds", dds_mipmaps(Image.fromarray(pixels), smallest=1))
    materials = [material("ground_0_0", "ground_0_0.dds"), material("ground_-1_0", "ground_-1_0.dds"), material("ground_far", "ground_far.dds")]
    # A horizontal roof surface uses the colour-quadrant texture to test snow independently of green pixels.
    if roof_material:
        materials[0].name = roof_material
    if ground_brightness is not None:
        for entry in materials[:2]:
            entry.props = [(p[0], ground_brightness / 2 if p[0] in {"ksAmbient", "ksDiffuse"} else p[1], *p[2:]) for p in entry.props]
    if ground_specular is not None:
        for entry in materials[:2]:
            entry.props = [*entry.props, *((k, float(v), (0, 0), (0, 0, 0), (0, 0, 0, 0)) for k, v in zip(("ksSpecular", "ksSpecularEXP"), ground_specular))]
    tree = kn5.Node(1, "map2lap", 1, matrix=IDENTITY)
    road = ground("1ROAD_ground_0_0", 0, 0.0, -TILE, grid=int(TILE / 2), height=hill_at) if hill else ground("1ROAD_ground_0_0", 0, 0.0, -TILE, grid=128 if ground_materials else GRID)
    if grass:
        road.name = "1GRASS_ground_0_0"
    tree.children = [road, ground("1GRASS_ground_-1_0", 1, -TILE, -TILE),
                     ground("nocol_far_1", 2, -2000.0, 0.0, 4000.0, -3.0), kn5.Node(1, "AC_START_0", 1, matrix=START), *timing_nodes]
    if ai_moves:
        # A street with two distinct edges in view for the band and its correction tests.
        textures[0] = (textures[0][0], dds(((92, 92, 92),)))
        road.vertices["pos"][:, 0] = 121 + road.vertices["pos"][:, 0] * (14 / TILE)
        # Grass verges run the length of the street. A tile-wide shoulder would make
        # a free-mode ribbon several hundred metres wide even on a town street.
        for name_suffix, edge in (("left", 115), ("right", 135)):
            verge_mesh = ground("1GRASS_verge_" + name_suffix, 1, 0, -TILE)
            verge_mesh.vertices["pos"][:, 0] = edge + verge_mesh.vertices["pos"][:, 0] * (6 / TILE)
            tree.children.append(verge_mesh)
        for gate, z in (("AC_AB_START", -44), ("AC_AB_FINISH", -230)):
            for side, x in (("L", 123), ("R", 133)):
                tree.children.append(obj_to_kn5.empty(gate + "_" + side, (x, 0, z), (0, 0, -1)))
    if hairpin:
        tree.children[0], hairpin_path, length = downhill_hairpin()
        for gate, x, z, height, direction in (("START", 128, -44, -.16, -1), ("FINISH", 160, -35, (75-length)*.04, 1)):
            for side, offset in (("L", -3), ("R", 3)):
                tree.children.append(obj_to_kn5.empty(f"AC_AB_{gate}_{side}", (x+offset, height, z), (0,0,direction)))
    if terrain_cell_m == 1:
        # A full 1 m tile exceeds 65,535 vertices: use the actual export splitter rather than wrapping its indices.
        x, z = np.meshgrid(np.arange(257.), np.arange(-256., 1.))
        points = np.c_[x.ravel(), np.zeros(x.size), z.ravel()]
        a = (np.arange(256)[:, None] * 257 + np.arange(256)).ravel()
        faces = np.r_[np.c_[a, a + 257, a + 1], np.c_[a + 1, a + 257, a + 258]]
        fine = obj_to_kn5.mesh_nodes("1ROAD_ground_0_0", 0, True, points, points[:, [0, 2]] / TILE, faces, up=True)
        tree.children = fine + tree.children[1:]
    listed = {}
    if car and car != "generated" and parked_cars:
        materials.append(material("cars", "ground_far.dds"))
        node, entry = parked_car(sum(c.cls == 2 for c in tree.children), len(materials) - 1)
        tree.children.insert(-1, node)
        if car == "listed":
            listed["t_0_0"] = entry
    if house:
        node, entry = house_with_sign(sum(c.cls == 2 for c in tree.children), 0)
        tree.children.insert(-1, node)
        if house == "editable":
            ring = [[120., -68.], [120., -58.], [136., -58.], [136., -68.]]
            entry["details"] = [{"asset": "generated-building", "footprint": ring,
                                 "parameters": {"roof": "flat", "pitch": 30}}, {}]
            # The front wall uses the residential panel band, repeated across four window bays.
            pos = node.vertices["pos"]
            front = (pos[:, 2] == -58.) & (node.vertices["uv"][:, 0] == .25)
            node.vertices["uv"][front] = np.c_[(pos[front, 0] - 120.) / 16., -.5015 - pos[front, 1] / 12. * .247]
            node.material = len(materials)
            materials.append(material("fac_00_1", "ground_0_0.dds"))
            roof = obj_to_kn5.mesh_nodes("nocol_bld_rsl_00_1", len(materials), False,
                np.array([[x, 12., z] for x, z in ring]), np.array(ring), np.array([[0, 1, 2], [0, 2, 3]]))[0]
            entry["faces"][0].append([sum(c.cls == 2 for c in tree.children), 0, 2])
            tree.children.insert(-1, roof)
            materials.append(material("rsl_00_1", "ground_far.dds"))
            door = obj_to_kn5.mesh_nodes("nocol_props_0_0", len(materials), False,
                np.array([[126., 0., -57.9], [127., 0., -57.9], [127., 2., -57.9], [126., 2., -57.9]]),
                np.array([[0., 0.], [1., 0.], [1., 1.], [0., 1.]]), np.array([[0, 1, 2], [0, 2, 3]]))[0]
            entry["kinds"].append("door")
            entry["at"].append([126.5, 0., -57.9])
            entry["parents"].append(0)
            entry["details"].append({})
            entry["faces"].append([[sum(c.cls == 2 for c in tree.children), 0, 2]])
            tree.children.insert(-1, door)
            materials.append(material("props", "ground_far.dds"))
        listed["t_0_0"] = entry
    if pole:
        nodes, entry = pole_with_wires(sum(c.cls == 2 for c in tree.children), 0, pole == "two")
        tree.children[-1:-1] = nodes
        listed["t_0_0"] = entry
    if verge:
        materials.append(material("edge_dirt", "ground_far.dds"))
        node = mesh("nocol_road_edge_dirt_0_0", len(materials) - 1,
                    [(134, 0.02, -75), (138, 0.02, -75), (134, 0.02, -20), (138, 0.02, -20)],
                    [(0, 1, 0)] * 4, [(0, 0), (1, 0), (0, -1), (1, -1)], [0, 2, 1, 1, 2, 3])
        tree.children.insert(-1, node)
    if walls:
        records = []
        profiles = [{"base": [[116, north], [128, north], [140, north]], "foot": [0, 0, 0], "top": [top] * 3,
                     "toward": [[0, -1]] * 3, "thick": [thick] * 3, "parapet": parapet}
                    for north, top, thick, parapet in ((75, 3, 2.4, False), (95, 6, 0.45, True))]
        P, T, UV, _mats, _M = roadmesh.tunnel([], (0, 0, 0), walls=profiles, objects=records)
        owners = np.concatenate([np.full(r["count"], k) for k, r in enumerate(records)])[T[:, 0]]
        T, owners = np.r_[T, T[:, ::-1]], np.r_[owners, owners]
        material_index = len(materials)
        materials.append(material("wall_stone", "ground_far.dds"))
        nodes = obj_to_kn5.mesh_nodes("1WALL_tunnel_stone_0_0", material_index, False, P[:, [0, 2, 1]] * [1, 1, -1], UV, T)
        first_mesh = sum(c.cls == 2 for c in tree.children)
        entry = {"kinds": [r["kind"] for r in records], "sorts": [r["kind"] for r in records],
                 "at": [[r["at"][0], r["at"][2], -r["at"][1]] for r in records], "parents": [-1] * len(records),
                 "faces": [[] for _ in records], "details": [r["details"] for r in records]}
        offset = 0
        for i, node in enumerate(nodes, first_mesh):
            node.lod_out = 100000.0
            for owner, begin, count in objectlist.runs_of(owners[offset:offset + len(node.indices) // 3]):
                entry["faces"][owner].append([i, begin, count])
            offset += len(node.indices) // 3
        tree.children[-1:-1] = nodes
        listed["t_0_0"] = entry
    if structure:
        # A real separate collision floor inside a ground road, with the same hill as the ordinary smoothing fixture.
        faces = road.indices.reshape(-1, 3)
        centre = road.vertices['pos'][faces].mean(axis=1)
        keep = ~((centre[:, 0] > 120) & (centre[:, 0] < 136) & (centre[:, 2] > -100) & (centre[:, 2] < -60))
        road.indices = faces[keep].ravel()
        x, z = np.meshgrid(np.arange(120., 138., 2.), np.arange(-100., -58., 2.))
        points = np.c_[x.ravel(), [hill_at(v) for v in z.ravel()], z.ravel()]
        cols = x.shape[1]
        a = (np.arange(x.shape[0] - 1)[:, None] * cols + np.arange(cols - 1)).ravel()
        tris = np.r_[np.c_[a, a + cols, a + 1], np.c_[a + 1, a + cols, a + cols + 1]]
        tree.children.extend(obj_to_kn5.mesh_nodes('1WALL_deck_con_0_0' if structure in ('tunnel', 'tunnel_joint') else '1ROAD_deck_0_0', 0, True, points, points[:, [0, 2]] / TILE, tris, up=True))
        # Older KN5s have a separate asphalt skin 1 cm above the collision floor.
        skin = points.copy(); skin[:, 1] += 0.01
        skin_nodes = obj_to_kn5.mesh_nodes('nocol_road_asphalt_2lane_0_0', 0, True, skin, skin[:, [0, 2]] / TILE, tris, up=True)
        for node in skin_nodes:
            node.lod_out = 100000.0
        tree.children.extend(skin_nodes)
        if structure in ("bridge_joint", "tunnel_joint"):
            materials.append(material("asphalt", "ground_far.dds"))
            joint = np.array([[x, hill_at(z) + .05, z] for z in (-60., -59.5) for x in (120., 136.)])
            nodes = obj_to_kn5.mesh_nodes("1ROAD_ground_0_0_1", len(materials) - 1, True, joint,
                                          joint[:, [0, 2]], np.array([[0, 2, 1], [1, 2, 3]]), up=True)
            tree.children.extend(nodes)
        if structure == "railing":
            edge = np.array([[118., 66.], [128., 66.], [138., 68.]])
            p, t, uv = roadmesh.barrier_solid(edge, [[0, 1]] * 3, [hill_at(-n) for n in edge[:, 1]], [.84] * 3)
            nodes = obj_to_kn5.mesh_nodes("1WALL_deck_con_0_0", 0, False, p[:, [0, 2, 1]] * [1, 1, -1], uv, np.r_[t, t[:, ::-1]])
            for node in nodes:
                node.lod_out = 100000.
            tree.children.extend(nodes)
    kn5.write(os.path.join(root, name + ".kn5"), textures, materials, tree)
    trackedits.clear(name)
    if car == "generated" and parked_cars:
        part = Path(root, ".parked.obj")
        tile = objectlist.TileList()
        tile.parked.append({"key": "p3_the_pantheress_a", "paint": "White", "at": [138, 0, -70],
                            "basis": np.eye(3).ravel().tolist()})
        tile.save(part)
        parkedmodels.finish_build(Path(root, name + ".kn5"), [part])
    plants = {"next": 2, "trees": {"0": tree_at("spruce", 40.0, -200.0, 12.0), "1": tree_at(tree_model, 128.0, -130.0, tree_height)}} if with_trees else None
    if tree_positions is not None:
        plants = {"next": len(tree_positions), "trees": {str(i): tree_at("spruce", x, z, 12.) for i, (x, z) in enumerate(tree_positions)}}
    if plants and tree_spacing_m:
        part = os.path.join(root, ".build_trees.obj")
        original = objectlist.TileList()
        original.treefx = list(plants["trees"].values())
        original.save(part)
        buildscenery.thin_trees([part], tree_spacing_m)
        plants = objectlist.collect_treefx([part])
    objectlist.write(os.path.join(root, name + ".kn5"), listed, plants)
    os.makedirs(os.path.join(root, "extension"), exist_ok=True)
    make_track_folder.write_trees(root, plants)
    if name != "gamma":
        parts = []
        for ty in (-1, 0):
            px, py = ((-1, 0) if ty == -1 else (0, 0)) if ground_materials else (0, ty)
            part = os.path.join(root, f"t_{px}_{py}.obj")
            paint = editorinfo.Paint(part, px, py, 256 if ground_materials and ty == 0 else 32)
            if ground_materials and ty == 0:
                labels = [f"gc_field{k}" for k in range(ground_materials)]
                ids = np.broadcast_to(np.minimum(ground_materials - 1, np.arange(256) * ground_materials // 256), (256, 256)).astype(np.uint8)
                paint.base(labels, ids)
                yy, xx = np.indices((256, 256))
                soft = np.rint(45 * np.maximum(0, 1 - np.hypot(xx - 128, yy - 128) / 64)).astype(np.uint8)
                for label in labels:
                    paint.layer(label, soft)
            elif ground_split:
                # Match the source resolution so the split's two material fields have the same physical UV boundary.
                ids = np.broadcast_to((np.arange(256) >= 128).astype(np.uint8), (256, 256)).copy()
                paint.base(["gc_meadow", "road_asphalt"], ids)
            else:
                paint.base([ground_material or ("gc_meadow" if grass else "road_asphalt")], np.zeros((32, 32), np.uint8))
            features = [{"id": "fixture-road", "layer": "roads", "tags": {"highway": "residential"},
                         "spec": {"width": 16, "kind": "paved"},
                         "geometry": [[[128, -256], [128, -80], [128, 0], [128, 256]]]}] if hill else []
            if margin_profile and ty == -1:
                # The fixture crosses two different mapped street widths.
                features = [dict(id=str(z), layer="roads", tags={"highway": "residential"},
                                 spec={"kind": "paved", "width": width}, geometry=[[[128, z], [128, end]]])
                            for z, end, width in ((0, -140, 5.7), (-140, -256, 6.2))]
            if hairpin and ty == -1:
                features = [dict(id="hairpin", layer="roads", tags={"highway":"residential"},
                                 spec={"kind":"paved", "width":6}, geometry=[hairpin_path])]
            if structure and features:
                features[0]['level_ranges'] = [[156 / 512, 196 / 512, structure]]
            paint.finish(features=features)
            parts.append(part)
        editorinfo.install(os.path.join(root, name + ".kn5"), parts)
    with open(os.path.join(root, "data", "map2lap_route.txt"), "w", encoding="utf-8") as f:
        stations = [0, 100, 140, 180, 250] if margin_profile else [0, 250]
        path = hairpin_path if hairpin else [(128, -m) for m in stations]
        f.write(f"anchor {ANCHOR[0]} {ANCHOR[1]}\n" + "".join(f"{x} {z}\n" for x, z in path))
    current = track_version or version.TRACK_VERSION
    mytracks.save(root, {"version": current, "track_version": current, "title": title, "points": [[42.9, 9.36], [north, 9.36]],
                         "width": corridor_width, "area": None, "length_m": 250.0, "area_m": None, "tiles": 2,
                         "built": built or time.time(), "line": [[42.9, 9.36], [north, 9.36]], "terrain_cell_m": terrain_cell_m,
                         "parked_cars": parked_cars, "tree_spacing_m": tree_spacing_m, "ground_quality": ground_quality,
                         "infer_sidewalks": infer_sidewalks, "auto_stitch": auto_stitch, "generate_ai_line": generate_ai_line, **(circuit or {})})
    if margin_redraw:
        def anchor(m):
            return dict(metre=m, level=0, origin=list(ANCHOR), context=[[128, -m-d] for d in (-5, 0, 5)])
        # This short redraw before the selected stretch adds 23 samples to the installed spline.
        redraw = dict(id="ink", kind="redraw", free=True, anchor=anchor(64), end=anchor(94), points=[[129, 0, -79]])
        mytracks.save(root, {**mytracks.load(root), "edits": {"aiCorrections": [redraw]}})
    if files:
        os.makedirs(os.path.join(TMP, "out", "tracks", name, "tiles"), exist_ok=True)
        with open(os.path.join(TMP, "out", "tracks", name, "tiles", "x.bin"), "wb") as f:
            f.write(b"x" * 2000000)


def remove_tree(path):
    """path gone. A request of the test before can still hold one of its files (Windows then refuses to delete it): what stayed
    behind would meet the next test as its own. Not gone after a while: that test can't start clean, so it says so."""
    for _ in range(RESET_TRIES):
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            return
        time.sleep(RESET_WAIT_S)
    raise RuntimeError(f"still there: {path}")


def official_track(version=1):
    """An official track as published: Delta Official, zipped in its folder m2l_delta with its official mark, in the
    catalog with its download served from memory (official._open's stand-in). Its folder is not left in AC."""
    import hashlib, io, zipfile
    name = "m2l_delta"
    root = Path(AC, "content", "tracks", name)
    installed = root.with_name(".e2e_installed_" + name)
    if root.exists():                   # (the version installed stays as it is)
        root.rename(installed)
    # More than six visible meshes leave parts to batch after the first parallel requests.
    make_track(name, "Delta Official", built=time.time() - 3 * 86400, north=42.93, with_trees=False,
               car="generated", house=True, pole=True, verge=True, structure="bridge")
    info = json.loads((root / mytracks.FILE).read_text(encoding="utf-8"))
    info["official"] = {"id": "delta", "version": version}
    (root / mytracks.FILE).write_text(json.dumps(info), encoding="utf-8")
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for f in sorted(root.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(root.parent).as_posix())
    shutil.rmtree(root)
    if installed.exists():
        installed.rename(root)
    raw = stream.getvalue()
    url = f"{official.DOWNLOADS}delta-v{version}/{name}.zip"
    catalog["files"] = {url: raw}
    catalog["entries"] = [{"id": "delta", "folder": name, "version": version, "title": "Delta Official", "kind": "route",
                           "length_m": 1000.0, "tiles": 2, "kn5_bytes": len(raw), "download_bytes": len(raw),
                           "description": "A short climb for the tests.", "published": "2026-12-07",
                           "parts": [{"url": url, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}]}]


def fill():
    """Everything as new: the tracks, a car, the settings."""
    if build_thread and build_thread.is_alive():
        stopped.set()
        build_thread.join()
    reports.clear()
    mp_grid.clear()
    server.hosting.close()
    server.lobby_member.update(id=None, state=None, checksum=None, track=None)
    lobby_site.clear()
    lobby_site.update(mine=None, members={}, starts=0, remote_members={}, remote_starts=0)
    calls.clear()
    release.clear()
    stopped.clear()
    ac_open.clear()
    lane_publish.set()
    guide_reply.set()
    server.job.update(state="idle", log=[], result=None, error=None, progress=None, started=None, ended=None, plan=None)
    server.running.update(proc=None, clearing=False)
    for d in (AC, os.path.join(TMP, "out"), os.path.join(TMP, "library"), os.path.join(TMP, "cache"), os.path.join(TMP, "assets")):
        remove_tree(d)
    os.makedirs(os.path.join(AC, "content", "cars", "car_a", "skins", "default"))
    os.makedirs(os.path.join(AC, "content", "cars", "car_b", "skins", "default"))
    car = Path(AC, "content/cars/car_b")
    roof = ground("Body", 0, -1, -2, size=2, grid=1)
    model = kn5.Node(1, "car", 1, matrix=IDENTITY, children=[roof])
    paint = [material("Carpaint", "paint.dds")]
    kn5.write(car / "car_b.kn5", [("paint.dds", dds_mipmaps(Image.new("RGB", (4, 4), "red"), smallest=1))], paint, model)
    kn5.write(car / "car_b_lod_b.kn5", [], paint, model)
    (car / "skins/team_blue").mkdir()
    (car / "skins/team_blue/paint.dds").write_bytes(dds_mipmaps(Image.new("RGB", (4, 4), "blue"), smallest=1))
    car_ui = Path(AC, "content/cars/car_b/ui")
    car_ui.mkdir()
    (car_ui / "ui_car.json").write_text('{"name":"Touring car B"}', encoding="utf-8")
    Path(AC, "acs.exe").touch()
    Path(AC, "alternate/content/tracks").mkdir(parents=True)
    os.makedirs(os.path.join(AC, "content", "cars", "car_a", "ui"))
    with open(os.path.join(AC, "content", "cars", "car_a", "ui", "ui_car.json"), "w", encoding="utf-8") as f:
        json.dump({"name": "Test Car"}, f)
    now = time.time()
    make_track("alpha", "Alpha Test", built=now)
    make_track("beta", "Beta Test", built=now - 60)
    make_track("gamma", "Gamma Old", files=False, built=now - 120, track_version="0.0.1", north=42.91)
    brands = Path(AC, "content/tracks/ks_brands_hatch")
    brands.mkdir()
    nodes = [kn5.Node(1, name, 1, matrix=IDENTITY) for name in
             ("AC_START_0", "AC_START_1", "AC_START_2", "AC_HOTLAP_START_0", "AC_TIME_0_L", "AC_TIME_0_R")]
    kn5.write(brands / "ks_brands_hatch.kn5", [], [], kn5.Node(1, "root", 1, matrix=IDENTITY, children=nodes))
    (brands / "indy/ai").mkdir(parents=True)
    (brands / "indy/ai/fast_lane.ai").write_bytes(b"fixture lane")
    for layout in ("gp", "indy"):
        (brands / layout / "data").mkdir(parents=True)
        (brands / layout / "data/surfaces.ini").touch()
        (brands / f"models_{layout}.ini").write_text("[MODEL_0]\nFILE=ks_brands_hatch.kn5\n")
        ui = brands / "ui" / layout
        ui.mkdir(parents=True)
        if layout == "gp":
            Image.new("RGBA", (160, 96), "white").save(brands / layout / "map.png")
        else:
            Image.new("RGBA", (96, 80), "white").save(ui / "outline.png")
        (ui / "ui_track.json").write_text(json.dumps({"name": f"Brands Hatch - {layout.title()}",
                                                      "tags": ["original", "circuit"], "pitboxes": 24, "city": "Fawkham",
                                                      "country": "Great Britain", "length": 1929 if layout == "indy" else 3908}))
    catalog["offline"] = False
    official_track()
    server.official_state.update(state="idle", id=None, done=0, total=0, error=None)
    if os.path.exists(settings.FILE):
        os.remove(settings.FILE)
    settings.save({"ac_path": AC, "clean": False, "debug_app": False})


def feedback_entry(ticket, **entry):
    """Append a message or status to the fixture's ticket history."""
    number = 1 + sum(len(report["messages"]) for report in reports)
    ticket["messages"].append({"id": number, "created_at": "2026-11-25T10:00:00Z", **entry})
    return number


def feedback_service(key, suffix="", fields=None, images=()):
    """Stand in for the remote installation's inbox, without making an HTTP request."""
    if fields is None:
        return {"reports": reports}
    if not suffix:
        ticket = {"id": len(reports) + 1, "kind": fields["kind"], "messages": []}
        reports.insert(0, ticket)
    else:
        ticket = next(report for report in reports if report["id"] == int(suffix.split("/")[1]))
    ticket["status"] = "new"
    number = feedback_entry(ticket, type="message", author="sender", text=fields["message"], images=len(images))
    return {"id": number if suffix else ticket["id"]}


def stand_ins():
    """All that would reach out of TMP. Checked at the end: a test must never touch the real folders."""
    settings.FILE = os.path.join(TMP, "settings.json")
    server.ROOT = mytracks.ROOT = TMP
    server.musicsource.DEMO = Path(TMP, "assets/music/synth_demo.ogg")
    server.musicsource.IMPORTS = Path(TMP, "library/music")
    server.musicsource.CATALOG = Path(TMP, "out/godosurf/songs")
    server.musicsource.BUNDLED = Path(TMP, "assets/music/songs")
    materiallibrary.ROOT = TMP
    objectlibrary.ROOT = TMP
    surfaceindex.CACHE_ROOT = Path(TMP, "out", "editor-selection")
    server.MARK = os.path.join(TMP, "out", "build_running.json")

    def record(name, value=None):
        def stand_in(*args, **_kw):
            calls.append([name, *[a for a in args if isinstance(a, (str, int, float))]])
            return value
        return stand_in

    def circuit_route(points):
        """A closed lap over the (lat, lon) pins with 1000 m per leg. Pure."""
        if len(points) < 2:
            raise circuitlap.NoLap("Set at least two pins")
        return circuitlap.Lap([*points, points[0]], 1000.0 * len(points), [], [1000.0 * i for i in range(len(points))])

    generator.route = lambda points: ([list(p) for p in points], 1000.0 * (len(points) - 1))
    generator.circuit_draft = generator.route
    generator.circuit_route = circuit_route
    generator.place = lambda lat, lon: ("Testtown", f"Part {round(lat * 100) % 7}")
    generator.auto_title = lambda points=None, area=None: "Testtown Area" if area else "Testtown Route"
    generator.search = lambda q: {"springfield": [{"name": "Springfield, Illinois, United States", "lat": 39.8, "lon": -89.6},
                                                  {"name": "Springfield, Massachusetts, United States", "lat": 42.1, "lon": -72.6}],
                                  "onlyone": [{"name": "Onlytown, Somewhere, Country, Far", "lat": 47.0, "lon": 11.0}]}.get(q.lower(), [])
    version.latest = lambda fresh=False: dict(release) or {"version": version.VERSION, "url": "https://example.invalid/", "archive": None}
    updater.possible = lambda root=None: False
    server.OFFICIAL_CATALOG = os.path.join(TMP, "out", "official-catalog.json")

    def fetch_catalog(timeout=10):
        if catalog["offline"]:
            raise OSError("offline")
        return official.parse_catalog({"schema": official.SCHEMA, "tracks": catalog["entries"]})
    official.fetch_catalog = fetch_catalog
    official._open = lambda url: __import__("io").BytesIO(catalog["files"][url])
    # Ordinary page tests start with a working patch; installation warnings supply their own local-status responses.
    server.feedback._call = feedback_service
    def multiplayer_service(path="next", fields=None):
        if path == "appearance":
            return {"race_id": "one", "cars": [{"slot": 0, "model": "car_b", "skin": ""},
                                                {"slot": 1, "model": "car_b", "skin": "team_blue"}]}
        if path == "live":
            return {"state": "idle", "cars": []}
        if path == "track/delta/1":
            return catalog["entries"][0]
        notice = {}
        if path == "roll":
            assert fields["round_id"] == "round-1" and fields["track_version"] == 1
            if lobby_site["mine"] or lobby_site["remote_members"]:
                notice = {"warning": "Your lobby closed or was left when you entered the Map2Lap race."}
                lobby_site.update(mine=None, remote_members={})
            mp_grid["entry"] = {"name": fields["name"], "car": fields["car"], "roll": 63}
        if path == "car":
            assert fields["round_id"] == "round-1" and fields["car"] in ("car_a", "car_b")
            mp_grid["entry"]["car"] = fields["car"]
        if path == "leave":
            assert fields == {"round_id": "round-1"}
            mp_grid.pop("entry", None)
            mp_grid["removed"] = True
        now = int(time.time()*1000)
        entry = mp_grid.get("entry")
        ticket = None
        if mp_grid.get("closed") and entry:
            ticket = dict(race_id="round-1", slot=3, track="m2l_delta", track_version=1,
                          car=entry["car"], name=entry["name"], host="203.0.113.42", port=9600,
                          conditions={**server.weather.DEFAULT, "kind":"rain", "intensity":"heavy", "season":"autumn"},
                          start_at_ms=now+90000, password="private-e2e-ticket")
        return dict(round_id="round-2" if ticket else "round-1", track="m2l_delta",track_version=1,
                    cars=["car_a", "car_b"],grid_size=12,registration="closing",scheduled_ms=now+900000,server_time_ms=now,
                    entries=[entry] if entry and not ticket else [],entry=None if ticket else entry,
                    starting_grid=[dict(position=1, name=entry["name"], kind="player", roll=entry["roll"])]
                    if entry and not ticket else [],
                    removed=mp_grid.get("removed", False),join=ticket, **notice)
    server.multiplayer.request = multiplayer_service

    def lobby_service(path, fields=None, method=None):
        """The site's lobby API, as far as the page's tests reach it."""
        remote_view = dict(id=REMOTE, track="m2l_remote", title="Remote Ring", kind="route", length_m=1000.0,
                           session=lobby_site.get("remote_session", "race"), started=bool(lobby_site["remote_starts"]),
                           region="Testtown, Testland", car="car_a", laps=None, host="Zoe", slots=8, password=False,
                           version=version.TRACK_VERSION, overture=None, osm=None,
                           conditions={k: v for k, v in server.weather.DEFAULT.items() if k != "windscreenSnow"})
        notice = {}
        if fields is not None and (not path or path.endswith("/join")) and mp_grid.pop("entry", None):
            mp_grid["removed"] = True
            notice = {"warning": "Left your Map2Lap race entry to enter the lobby."}
        mine = lobby_site["mine"]
        listed = [{**remote_view, "members": 1 + len(lobby_site["remote_members"])}]
        if mine and mine.get("listed"):
            listed.insert(0, {**mine["item"], "members": 1, "started": bool(mine.get("password"))})
        if path == "" and fields is not None:
            lobby_site["mine"] = {"id": "0" * 8 + "-0000-4000-8000-" + "0" * 12, "body": fields, "item": dict(
                id="0" * 8 + "-0000-4000-8000-" + "0" * 12, track=fields["track"], title=fields["title"],
                kind=fields["kind"], session=fields["session"], length_m=fields["length_m"], region=fields["region"], car=fields["car"],
                laps=fields["laps"], host=fields["name"], slots=fields["slots"], password=False,
                source=fields.get("source"), layout=fields.get("layout"), track_version=fields.get("track_version"),
                version=fields.get("version"), overture=fields.get("overture"), osm=fields.get("osm"),
                conditions=fields["conditions"])}
            lobby_site["starts"] = 0
            return {**notice, "id": lobby_site["mine"]["id"], "reachable": False,
                    "relay": {"host": "relay.test", "port": 9690, "token": "e2e-token"}}
        if path == "mine":
            lobby_site["mine"] = None
            return {"closed": True}
        if path == "":
            return listed
        lobby_id, _, action = path.partition("/")
        if mine and lobby_id == mine["id"]:
            if action == "start":
                lobby_site["starts"] += 1
                mine["password"] = fields["server_password"]
            elif action == "end" and mine.get("password") == fields["server_password"]:
                mine.pop("password")
            view = {**mine["item"], "started": bool(mine.get("password")), "members": [dict(name=mine["body"]["name"], state="ready", progress=1, reason=None,
                                                    host=True), *mine.get("guests", {}).values()], "starts": lobby_site["starts"], "you": "host",
                    "info": None if mine["body"].get("source") in ("kunos", "official") else {"code": mine["body"]["code"], "checksum": mine["body"]["checksum"]}, "ticket": None}
            if mine.get("password"):
                view["ticket"] = dict(host="198.51.100.1", port=9600, password=mine["password"], car=mine["item"]["car"],
                                      track=mine["item"]["track"], track_version=mine["item"]["track_version"], source=mine["item"].get("source"), layout=mine["item"].get("layout") or "", conditions=mine["item"]["conditions"],
                                      laps=mine["item"]["laps"], session=mine["item"]["session"], kind=mine["item"]["kind"], name=mine["body"]["name"])
            return view
        if lobby_id != REMOTE:
            raise server.multiplayer.Refused("no such lobby", 404)
        me = lobby_site["remote_members"]
        if action == "join":
            me["Test Driver"] = dict(name=fields["name"], state="joined", progress=None, reason=None, host=False)
        elif action == "leave":
            me.clear()
            return {"left": True}
        elif action == "state":
            me["Test Driver"].update(state=fields["state"], progress=1 if fields["state"] == "ready" else fields.get("progress"),
                                     reason=fields.get("reason"))
        code = trackcode.encode({"points": [[42.9, 9.36], [42.902, 9.36]], "width": 100, "title": "Remote Ring",
                                 "track_version": version.TRACK_VERSION})
        mine_state = me.get("Test Driver")
        ticket = None
        if lobby_site["remote_starts"] and mine_state and mine_state["state"] == "ready":
            ticket = dict(host="203.0.113.77", port=9600, password="remote-secret", car="car_a", track="m2l_remote",
                          conditions=remote_view["conditions"], laps=None, kind="route", session=remote_view["session"], name=mine_state["name"])
        return {**notice, **remote_view, "members": [dict(name="Zoe", state="ready", progress=1, reason=None, host=True), *me.values()],
                "starts": lobby_site["remote_starts"], "you": "member" if mine_state else None,
                "info": {"code": code, "checksum": "e" * 64}, "ticket": ticket}

    class AcServer:
        """Kunos' acServer: nothing runs, the lobby only needs it to be there."""
        def __init__(self, ac, work):
            self.on = False
        def start(self, phase, setup, password, ports=None, admin_password=""):
            calls.append(["acserver", phase, setup["track"], setup["slots"]])
            self.on = True
        def stop(self):
            self.on = False
        def running(self):
            return self.on
        def ready(self, ports):
            return self.on
        def race_over(self, since):
            return False

    class Tunnel:
        """The lobby relay tunnel: up at once on lobby port 9700."""
        def __init__(self, host, port, token):
            self.up = True
        def start(self):
            return 9700
        def alive(self):
            return self.up
        def close(self):
            self.up = False
    class Feed:
        """Current views from the fixture's race desk and lobbies."""
        def want(self):
            pass

        def stop(self):
            pass

        def snapshot(self):
            listed, own = [], None
            for item in lobby_service(""):
                view = lobby_service(item["id"])
                listed.append({**item, "members": view["members"], "starts": view["starts"]})
            mine = lobby_site["mine"]
            if mine or lobby_site["remote_members"]:
                own = lobby_service(mine["id"] if mine else REMOTE)
                own.pop("info")
            return dict(grid=multiplayer_service(), lobbies=listed, lobby=own, live=None, state="open", silent_s=0,
                        grid_age_s=0, ready={"grid", "lobbies", "lobby"})

        def listen(self):
            return queue.Queue(1)

        def unlisten(self, listener):
            pass

    def site_get(path):
        prefix, _, item = path.partition("/")
        if prefix == "races":
            return multiplayer_service(item)
        assert prefix == "lobbies"
        return lobby_service(item)

    server.feed = Feed()
    server.multiplayer.site_get = site_get
    server.lobby.report = lambda lobby_id, fields: lobby_service(f"{lobby_id}/state", fields)
    server.lobby.request = lobby_service
    lobby.acserver.install_track_data = lambda ac, folder: calls.append(["acserver track", Path(folder).name])
    # (the test tracks store TRACK_VERSION as the app version that built them: a fresh one is "this version")
    lobbyfresh.current_data = lambda refresh: {"version": version.TRACK_VERSION, "overture": None, "osm": None}
    lobbyfresh.start_places = lambda ui: 8
    lobbydigest.driving_checksum = lambda folder: "e" * 64
    server.hosting = lobby.Hosting(site=lobby_service, feed=server.feed, server=AcServer, tunnel=Tunnel,
                                   current_data=lobbyfresh.current_data, checksum=lobbydigest.driving_checksum,
                                   work=Path(TMP, "out", "lobby"), ticker=False, busy_ports=lambda ports: [])
    server.multiplayer.driver = lambda path: "Test Driver"
    server.multiplayer.watch = lambda path: None  # The fixture owns/reset the temporary AC session itself.
    system.proton = lambda ac: "test-proton"
    server.csp.inspect = lambda ac: {"status": "installed", "version": "0.2.11", "build": 3465, "enabled": True}
    mapcache.usage = lambda: (5000000, 3)
    mapcache.clear = lambda: (calls.append(["map data cleared"]), 5000000)[1]
    real_play = server.play
    def play(name, clock=None, weather_options=None, car=None, *, session=None, laps=None, ai=None, grip=None, record=False, stock_layout=None, skin=None, music_no_damage=False, music_no_fuel=False, music_traffic=False, music_oncoming=False, music_density="light", music_speed="default", music_balance=50, music_shuffle=False, music_off=False, music_live=None):
        if stock_layout is not None or Path(AC, "content/tracks", name, server.musictrack.MARKER).is_file():
            race = Path(server.race_ini())
            if not race.exists():
                race.parent.mkdir(exist_ok=True)
                race.write_text("[RACE]\nMODEL=car_a\n")
            return real_play(name, clock, weather_options, car, session=session, laps=laps, ai=ai, grip=grip, stock_layout=stock_layout, skin=skin,
                             music_no_damage=music_no_damage, music_no_fuel=music_no_fuel, music_traffic=music_traffic, music_oncoming=music_oncoming, music_density=music_density, music_speed=music_speed, music_balance=music_balance, music_shuffle=music_shuffle, music_off=music_off)
        calls.append(["play", name] if laps is None else ["play", name, laps])
        if record:
            return real_play(name, clock, weather_options, car, session=session, record=True)
        return 200, {"ok": True}
    server.play = play
    server.race_ini = lambda: str(Path(AC, "cfg/race.ini"))
    system.ensure_steam = lambda: True
    def start_ac(*args, **kwargs):
        ac_open.set()
        ini = server.multiplayer._ini(Path(server.race_ini()).read_bytes())
        if ini.get("REMOTE","ACTIVE",fallback="0") == "1":
            calls.append(["online layout", ini["RACE"]["TRACK"], ini["RACE"]["CONFIG_TRACK"]])
            calls.append(["online session", ini["SESSION_0"]["TYPE"]])
            calls.append(["online",ini.get("REMOTE","SERVER_IP"),ini.get("RACE","TRACK"),ini.get("REMOTE","REQUESTED_CAR")])
            calls.append(["race weather",ini["LIGHTING"]["__CM_WEATHER_TYPE"],ini["LIGHTING"]["__MAP2LAP_SEASON"],
                          Path(AC, "extension/weather-controllers/map2lap/controller.lua").is_file()])
        else:
            calls.append(["offline session", ini["SESSION_0"]["TYPE"], ini["RACE"]["CARS"], ini["SESSION_0"].get("LAPS")])
            calls.append(["offline layout", ini["RACE"]["TRACK"], ini["RACE"]["CONFIG_TRACK"]])
    system.start_ac = start_ac
    calculate = server.ailanejobs.compute
    def lane_worker(*args):
        result = calculate(*args)
        if not lane_publish.wait(30):
            raise ValueError("Test did not release the calculated AI line")
        return result
    server.ailanejobs.compute = lane_worker

    move_preview = server_editor._move_preview
    def held_guide(model, body):
        result = move_preview(model, body)
        if body.get("guide") and not guide_reply.wait(45):
            raise ValueError("Test did not release the editing guide")
        return result
    server_editor._move_preview = held_guide
    system.running = lambda exe: exe == "acs.exe" and ac_open.is_set()
    server.browse_folder = record("browse")
    server.start_build = start_build
    system.kill_tree = lambda pid: stopped.set()
    server.tidy_interrupted = record("tidy")
    assert settings.FILE.startswith(TMP) and server.OFFICIAL_CATALOG.startswith(TMP) and server.ROOT == TMP and mytracks.ROOT == TMP and materiallibrary.ROOT == TMP


def start_build(name, title, points, width, area, terrain_cell_m=2, parked_cars=True, tree_spacing_m=0, ground_quality="sd",
                *, kind="route", circuit_source=None, ai_source=None, auto_stitch=False, generate_ai_line=True, infer_sidewalks=True):
    """As server.start_build, but the build is a few steps of waiting: its progress, its log, the track at the end."""
    if not settings.is_ac(settings.ac_path()):
        return 400, {"error": "Assetto Corsa folder not found: set it in Settings"}
    if not area and len(points) < 2:
        return 400, {"error": "Set a start and a finish, or draw an area"}
    if server.job["state"] in ("running", "stopping"):
        return 409, {"error": "A build is already running"}
    saved = server.saved_in_editor(name)
    if saved:
        return saved
    calls.append(["build", name, title])
    calls.append(["terrain", name, terrain_cell_m])
    calls.append(["scenery", name, parked_cars, tree_spacing_m])
    calls.append(["corridor", name, width])
    calls.append(["auto_stitch", name, auto_stitch])
    stopped.clear()
    server.running["proc"] = SimpleNamespace(pid=0)
    server.job.update(server.new_job(title, area, width, dict(terrain_cell_m=terrain_cell_m, parked_cars=parked_cars,
        tree_spacing_m=tree_spacing_m, ground_quality=ground_quality, auto_stitch=auto_stitch, infer_sidewalks=infer_sidewalks, generate_ai_line=generate_ai_line)))
    server.job["log"].append(f"Terrain grid: {terrain_cell_m} m")
    global build_thread
    build_thread = threading.Thread(target=_build, args=(name, title, terrain_cell_m, parked_cars, tree_spacing_m, width, ground_quality),
                     kwargs={"kind": kind, "points": points, "area": bool(area), "infer_sidewalks": infer_sidewalks, "auto_stitch": auto_stitch, "generate_ai_line": generate_ai_line}, daemon=True)
    build_thread.start()
    return 200, {"ok": True, "plan": server.job["plan"]}


def _build(name, title, terrain_cell_m=2, parked_cars=True, tree_spacing_m=0, width=100, ground_quality="sd", *, kind, points, area,
           auto_stitch=False, generate_ai_line=True, infer_sidewalks=True):
    phases = generator.AREA_PHASES if area else generator.PHASES
    for k, phase in enumerate(phases):
        if phase == "ai_line" and not generate_ai_line:
            continue
        server.job["progress"] = generator.build_progress(phase, 0, 0, area=area)
        server.job["log"].append(f"step {k}")
        if stopped.wait(BUILD_STEP_S):
            server.job.update(state="stopped", ended=time.time())
            server.running["proc"] = None
            return
    if "fail" in name:
        server.job.update(state="error", error="the generator ended with exit code 1 (see the log)", ended=time.time())
    else:
        circuit = {}
        if kind == "circuit":
            lap = generator.circuit_route(points)
            circuit = {"kind": kind, "points": points, "line": lap.coords, "length_m": lap.length_m}
        make_track(name, title, terrain_cell_m=terrain_cell_m, parked_cars=parked_cars, tree_spacing_m=tree_spacing_m,
                   corridor_width=width, ground_quality=ground_quality, circuit=circuit, auto_stitch=auto_stitch,
                   infer_sidewalks=infer_sidewalks, generate_ai_line=generate_ai_line, ai_moves=not area and kind == "route")
        server.job.update(state="done", ended=time.time(), result={
            "name": name, "kn5_bytes": 1500000, "seconds": 1.2, "tiles": 2, "area_m": None,
            "length_m": circuit.get("length_m", 250.0), "kind": kind})
    server.running["proc"] = None


class Handler(server.Handler):
    """The page's server and what only the tests ask for."""

    def do_GET(self):
        if self.path == "/__test/ground-weights":
            from app import trackdetail, trackedits, trackpaint
            now = trackedits.load(AC, "alpha")
            descriptor = trackpaint.descriptors(AC, "alpha", now["base"], now["paints"])[0]
            record, path, scan, filename = trackdetail._view(AC, "alpha", descriptor["version"])
            layout, weights, _coverage = trackdetail._semantic(AC, "alpha", record, path, scan, filename)
            width, height = layout["dimensions"]
            return self._send(200, {"dimensions": [width, height], "weights": [float(v[height // 2, width // 2]) for v in weights.values()]})
        if self.path == "/__test/calls":
            return self._send(200, calls)
        if self.path.startswith("/__test/fast-lane?name="):
            name = generator.slug(self.path.split("=", 1)[1])
            return self._send(200, (Path(AC, "content/tracks", name) / fastlane.FILE).read_bytes(), "application/octet-stream")
        if self.path.startswith("/__test/ai-hints?name="):
            name = generator.slug(self.path.split("=", 1)[1])
            path = Path(AC, "content/tracks", name, "data/ai_hints.ini")
            return self._send(200, path.read_bytes() if path.is_file() else b"", "text/plain; charset=ascii")
        if self.path.startswith("/__test/trees?name="):     # (the TreeFX trees AC gets: the track's trees.txt, each line read)
            name = generator.slug(self.path.split("=", 1)[1])
            path = os.path.join(AC, "content", "tracks", name, "extension", "trees", "trees.txt")
            with open(path, encoding="utf-8") as f:
                return self._send(200, [t for t in map(treefx.parse, f) if t])
        if self.path.startswith("/__test/meshes?name="):    # (what the track's own kn5 holds, as AC reads it: the Editor shows its source)
            name = generator.slug(self.path.split("=", 1)[1])
            tracks = kn5.read(os.path.join(AC, "content", "tracks", name, name + ".kn5"))
            return self._send(200, {m.name: len(m.indices) // 3 for m in kn5.walk_meshes(tracks["root"])})
        super().do_GET()

    def do_POST(self):
        if not self.path.startswith("/__test/"):
            return super().do_POST()
        body = self._body()
        if self.path == "/__test/reset":
            fill()
        elif self.path == "/__test/garage":
            sys.path.insert(0, os.path.join(REPO, "engine", "tests"))
            from garage_fixture import make_e30
            make_e30(AC)
        elif self.path == "/__test/garage-brakes":
            sys.path.insert(0, os.path.join(REPO, "engine", "tests"))
            from garage_fixture import make_e30, brake_car
            root = make_e30(AC)
            brake_car(root)
            brake_car(root.parent/"car_b", True)
        elif self.path in ("/__test/garage-rims","/__test/garage-suspension","/__test/garage-engine"):
            sys.path.insert(0, os.path.join(REPO, "engine", "tests"))
            from garage_fixture import make_e30, rim_car
            root = make_e30(AC)
            rim_car(root)
            path = root/"data/suspensions.ini"
            path.write_text(path.read_text().replace("BASEY=", "HUB_MASS=40\nSPRING_RATE=23000\nPROGRESSIVE_SPRING_RATE=0\n"
                "ROD_LENGTH=.1\nSTATIC_CAMBER=-1\nTOE_OUT=0\n"
                "WBTYRE_BOTTOM=0,0,0\nSTRUT_CAR=0,.4,0\nWBTYRE_TOP=0,.2,0\n"
                "WBCAR_STEER=.3,0,.1\nWBTYRE_STEER=0,0,.1\nSTRUT_TYRE=0,0,0\n"
                "WBCAR_BOTTOM_FRONT=.3,0,.15\nWBCAR_BOTTOM_REAR=.3,0,-.15\n"
                "WBCAR_TOP_FRONT=.23,.2,.1\nWBCAR_TOP_REAR=.23,.2,-.1\nBASEY="))
            curve = "FZ0=2492\nLS_EXPX=.9001\nLS_EXPY=.8351\nDX_REF=1.26\nDY_REF=1.23\n"
            (root / "data/tyres.ini").write_text("[HEADER]\nVERSION=10\n[COMPOUND_DEFAULT]\nINDEX=1\n" + "".join(
                f"[FRONT{suffix}]\nNAME={name}\nWIDTH=0.210\nRADIUS=0.28\nRIM_RADIUS=0.2032\n{curve}"
                f"[REAR{suffix}]\nNAME={name}\nWIDTH=0.260\nRADIUS=0.30\nRIM_RADIUS=0.2286\n{curve}"
                for suffix, name in (("", "Street"), ("_1", "Semislick"))))
            rim_car(root.parent / "car_b", True, cap=True)
            data = root.parent / "car_b/data"
            data.mkdir()
            (data / "car.ini").write_text("[BASIC]\nTOTALMASS=1200\n")
            (data / "suspensions.ini").write_text("[BASIC]\nCG_LOCATION=0.48\n" + "".join(
                f"[{a}]\nTYPE=DWB\nHUB_MASS=35\nSPRING_RATE=20000\nPROGRESSIVE_SPRING_RATE=10000\n" for a in ("FRONT","REAR")))
            (data / "setup.ini").write_text("".join(
                f"[SPRING_RATE_{side}F]\nMIN=15\nMAX=30\nSTEP=5\n" for side in "LR"))
            (data / "tyres.ini").write_text("[HEADER]\nVERSION=10\n[COMPOUND_DEFAULT]\nINDEX=0\n" + "".join(
                f"[{axle}]\nNAME=Vintage\nWIDTH=0.28\nRADIUS=0.36\nRIM_RADIUS=0.28\n" for axle in ("FRONT","REAR")))
            for folder in (root/"data",data):
                path = folder/"suspensions.ini"
                path.write_text(path.read_text().replace("HUB_MASS=", "DAMP_BUMP=2000\nDAMP_REBOUND=2500\n"
                    "DAMP_FAST_BUMP=1200\nDAMP_FAST_REBOUND=1600\nDAMP_FAST_BUMPTHRESHOLD=.04\n"
                    "DAMP_FAST_REBOUNDTHRESHOLD=.05\nHUB_MASS=")+"[ARB]\nFRONT=18000\nREAR=10000\n")
            with (data/"setup.ini").open("a") as setup:
                for key in ("DAMP_BUMP","DAMP_REBOUND"):
                    for side in "LR":
                        setup.write(f"[{key}_{side}F]\nMIN=1000\nMAX=3000\nSTEP=500\n")
                setup.write("[ARB_REAR]\nMIN=0\nMAX=15000\nSTEP=5000\n")
            if self.path == "/__test/garage-suspension":
                from garage_fixture import suspension_colour
                suspension_colour(root, add_body=True)
                for folder in (root/"data",data):
                    path = folder/"suspensions.ini"
                    path.write_text(path.read_text().replace("HUB_MASS=", "PACKER_RANGE=.045\nBUMP_STOP_RATE=60000\nHUB_MASS=")
                        +"[HEAVE_FRONT]\nSPRING_RATE=80000\nPROGRESSIVE_SPRING_RATE=0\n"
                        "DAMP_BUMP=2000\nDAMP_REBOUND=2500\nDAMP_FAST_BUMP=1200\nDAMP_FAST_REBOUND=1600\n"
                        "DAMP_FAST_BUMPTHRESHOLD=.04\nDAMP_FAST_REBOUNDTHRESHOLD=.05\n")
                with (data/"setup.ini").open("a") as setup:
                    for side in "LR":
                        setup.write(f"[PACKER_RANGE_{side}F]\nMIN=35\nMAX=55\nSTEP=5\n")
                    setup.write("[SPRING_RATE_HF]\nMIN=60\nMAX=100\nSTEP=10\n")
            Image.new("RGBA", (16, 16), "silver").save(root / "ui/badge.png")
            (root / "ui/ui_car.json").write_text(json.dumps({"name": "BMW M3 E30", "brand": "Test motors"}))
            if self.path == "/__test/garage-engine":
                from garage_fixture import transmission_cars
                transmission_cars(root)
        elif self.path == "/__test/garage-edit":
            copy = next(Path(AC, "content/cars").glob("m2l_e30_*"))
            (copy / "data/car.ini").write_bytes(b"edited")
        elif self.path == "/__test/feedback-news":
            ticket = next(report for report in reports if report["id"] == body["id"])
            if "status" in body:
                ticket["status"] = body["status"]
                feedback_entry(ticket, type="status", status=body["status"])
            else:
                feedback_entry(ticket, type="message", author="admin", text=body["text"], images=0)
        elif self.path == "/__test/lobby-tick":      # (the own lobby's tick: the site lists it now)
            lobby_site["mine"]["listed"] = True
            server.hosting.tick()
        elif self.path == "/__test/lobby-member":
            guests = lobby_site["mine"].setdefault("guests", {})
            guests[body["name"]] = dict(name=body["name"], state=body["state"], host=False, reason=None, progress=None)
        elif self.path == "/__test/lobby-start":     # (the stranger's lobby: its host presses Start)
            if "session" in body:
                lobby_site["remote_session"] = body["session"]
            lobby_site["remote_starts"] += 1
        elif self.path == "/__test/close-grid":
            mp_grid["closed"] = True
        elif self.path == "/__test/hold-lane":
            (lane_publish.clear if body["hold"] else lane_publish.set)()
        elif self.path == "/__test/hold-guide":
            (guide_reply.clear if body["hold"] else guide_reply.set)()
        elif self.path == "/__test/ai-line-legacy":
            path = Path(AC, "content/tracks", generator.slug(body["name"]), "data/map2lap_ai.json")
            record = json.loads(path.read_bytes())
            record.pop("metres", None)
            path.write_text(json.dumps(record), encoding="utf-8")
        elif self.path == "/__test/ac-running":
            (ac_open.set if body["running"] else ac_open.clear)()
            if not body["running"]:
                server.multiplayer.restore(Path(server.race_ini()))
        elif self.path == "/__test/builtin-models":
            Path(TMP, "assets").mkdir(exist_ok=True)
            Path(TMP, "assets/builtin-objects.json").write_text('{"version":1}', encoding="utf-8")
            if places := body.get("settlements"):
                folder = Path(AC, "content/tracks/alpha/data")
                (folder / "map2lap_settlements.json").write_text(json.dumps({"version": 1, "places": places}), encoding="utf-8")
        elif self.path == "/__test/cold-models":
            for relative in ("library", "assets", "cache", "out/sources", "out/edits", "out/model-assets"):
                shutil.rmtree(os.path.join(TMP, relative), ignore_errors=True)
        elif self.path == "/__test/release":
            release.update(body)
        elif self.path == "/__test/official":     # (offline: the site unreachable; version: a newer one published)
            catalog["offline"] = bool(body.get("offline"))
            if body.get("version"):
                official_track(body["version"])
        elif self.path == "/__test/rebuild":    # (the track built again: a new file, a new date)
            make_track(body["name"], body["title"], built=time.time() + 100, with_trees=body.get("trees", True), car=body.get("car"), house=body.get("house", False),
                       pole=body.get("pole", False), hill=body.get("hill", False), verge=body.get("verge", False), grass=body.get("grass", False),
                       ground_material=body.get("ground_material"), ground_split=body.get("ground_split", False),
                       ground_materials=body.get("ground_materials", 0), ground_brightness=body.get("ground_brightness"),
                       tree_height=body.get("tree_height", 30.0), ground_specular=body.get("ground_specular"), walls=body.get("walls", False),
                       tree_model=body.get('tree_model', 'spruce'), terrain_cell_m=body.get('terrain_cell_m', 2),
                       parked_cars=body.get('parked_cars', True), tree_spacing_m=body.get('tree_spacing_m', 0), tree_positions=body.get('tree_positions'), structure=body.get('structure'), roof_material=body.get('roof_material'), ground_quality=body.get('ground_quality', 'sd'), ai_moves=body.get('ai_moves', False),
                       hairpin=body.get('hairpin', False), margin_profile=body.get('margin_profile', False), margin_redraw=body.get('margin_redraw', False))
        elif self.path == "/__test/recording-track":
            nodes = [obj_to_kn5.empty("AC_TIME_0_" + side, (x, 0, -96), (0, 0, 1))
                     for side, x in (("L", 164), ("R", 172))]
            circuit = not body.get("stage")
            make_track("alpha", "Alpha Test", circuit={"kind": "circuit"} if circuit else None,
                       timing_nodes=nodes if circuit else (), ai_moves=not circuit, with_trees=False)
            folder = Path(AC, "content/tracks/alpha")
            theta = np.linspace(0, 2*np.pi, 96, endpoint=False)
            xyz = np.column_stack((128+40*np.cos(theta), np.zeros(96), -96+40*np.sin(theta)))
            if not circuit:
                xyz = np.column_stack((np.full(251,128),np.zeros(251),-np.arange(251)))
            np.savetxt(folder / fastlane.ROUTE, xyz[:, [0, 2]], header=f"anchor {ANCHOR[0]} {ANCHOR[1]}", comments="")
            route = ailinestate._route(folder, circuit)
            def anchor(m):
                return dict(metre=m, route=route.key, level=0, origin=list(ANCHOR), context=route.context(m).tolist())
            margins = [dict(id=f"brake{i}", kind="braking", value=.9, start=anchor(m), end=anchor(m+15))
                       for i, m in enumerate((20 if circuit else 50, 60, 120))]
            move = dict(id="bend", kind="move", anchor=anchor(90), free=True, range=20, routeOffset=1.)
            mytracks.save(folder, {**mytracks.load(folder), "edits":{"aiMargins":margins, "aiCorrections":[move]}})
            pts = np.zeros(len(xyz), fastlane.POINT)
            pts["pos"] = xyz
            fastlane._write_lane(folder / fastlane.FILE, pts, np.zeros(len(pts), fastlane.DETAIL))
            ailinestate.record_ready(folder, ailinestate.input_key(folder / "alpha.kn5", circuit), circuit=circuit,
                                     metres=route.metres[:-1] if circuit else route.metres)
            for file, contents in (("cfg/race.ini", "[RACE]\nMODEL=car_a\n"),
                                   ("system/cfg/assetto_corsa.ini", "[AC_APPS]\nENABLE_DEV_APPS=0\n")):
                ini = Path(AC, file)
                ini.parent.mkdir(parents=True, exist_ok=True)
                ini.write_text(contents)
        elif self.path == "/__test/finish-recording":
            folder = Path(AC, "content/tracks/alpha/ai")
            source, details, _ = fastlane.read_lane(folder / "fast_lane.ai")
            points = source.copy()
            candidate = folder / "fast_lane.ai.candidate"
            points["pos"][:, 0] += 1.5 if candidate.exists() else 1.
            if body.get("detour"):
                detour = slice(20,29) if mytracks.is_circuit(folder.parent) else slice(68,73)
                points["pos"][detour, 1] += 10
            if not mytracks.is_circuit(folder.parent):
                from app import recordingpractice
                trace = recordingpractice._current.trace
                n = 110 if body.get("partial") else len(points)
                if body.get("invalid"):
                    trace.write_text("partial")
                elif not body.get("cancel"):
                    np.savetxt(trace, np.column_stack((points["pos"][:n], np.tile([15.,.5,0.,0.], (n,1)))))
            elif body.get("invalid"):
                candidate.write_bytes(b"incomplete v7 file")
            elif not body.get("cancel"):
                fastlane._write_lane(candidate, points, details)
            ac_open.clear()
        elif self.path == "/__test/ai-line":
            lane = Path(AC, "content", "tracks", body["name"], fastlane.FILE)
            points = np.zeros(3, dtype=fastlane.POINT)
            points["pos"] = [(128, 0, 0), (128, 0, -80), (128, 0, -255)]
            points["length"], points["id"] = [0, 80, 255], [0, 1, 2]
            detail = np.zeros(len(points), dtype=fastlane.DETAIL)
            detail["speed"], detail["brake"] = [10, 20, 15], [0, .5, 0]
            detail["left"], detail["right"] = 3, 5
            detail["forward"], detail["normal"] = (0, 0, -1), (0, 1, 0)
            fastlane._write_lane(lane, points, detail)
        elif self.path == "/__test/cut":        # (a build writing it: the file ends halfway)
            path = os.path.join(AC, "content", "tracks", body["name"], body["name"] + ".kn5")
            with open(path, "r+b") as f:
                f.truncate(math.floor(os.path.getsize(path) / 2))
        self._send(200, {"ok": True})


class Quiet(server.Server):
    def handle_error(self, request, client_address):
        """(a test ended while its page still asked: nothing to report)"""


def main():
    stand_ins()
    fill()
    srv = Quiet(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print("PORT", srv.server_address[1], flush=True)
    sys.stdin.read()                    # (a killed test run leaves no server behind)
    shutil.rmtree(TMP, ignore_errors=True)
    os._exit(0)


if __name__ == "__main__":
    main()
