"""Build the terrain and write all tiles (build_tiles.py) as OBJ part files plus materials.

Object names follow the AC convention: the name decides the driving surface (1ROAD_, 1KERB_, 1GRASS_, 1WALL_), objects
without a digit at the start have no collision (markings, wires). Coordinates: Y up (x, z, -y).

    python -m track.make_obj          (in src/)
"""
import functools
import glob
import itertools
import json
import math
import os
import shutil
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from app import placement, system
from app.paths import ENGINE, ROOT, SRC
sys.path.insert(0, ENGINE)
if SRC not in sys.path:         # (after the chdir Python would no longer find our packages through "")
    sys.path.insert(1, SRC)
os.chdir(ENGINE)

import blockworker          # noqa: E402
import buildings            # noqa: E402
import cdae                 # noqa: E402
import geodesy              # noqa: E402
import medians              # noqa: E402
import parking              # noqa: E402
import roads as roadsmod    # noqa: E402
import vegetation           # noqa: E402
from scenery import bushes, cableways, dryness, facades, fences, ground, groundcover, informationsigns, leisure, propsmesh, roadtex, rocks, seating, townsignasset, trees, water  # noqa: E402
from track import buildscenery, editorinfo, objectlist, parallel  # noqa: E402

TILES = os.path.join(ROOT, "out", "tiles")
OUT = os.path.join(ROOT, "out", "obj")
TEX_SRC = os.path.join(ROOT, "assets", "textures")
CELL = ground.CELL          # water's lowering and wet lookup use the collision terrain's lattice
TERRAIN_UV_M = 8.0          # m per repeat of the grass texture
MAX_VERTS = 65000           # kn5: 16 bit indices per mesh
# GB a scenery process is first thought to need with HD ground (4096 px): measured at most 3.55 GB on Daluis (mountain
# road, rock faces) and 2.54 GB in central Lyon (GitHub #4: 10 at the 2 GB of parallel.GB_PER_WORKER ran out of RAM).
# Only the start: each tile's reported peak raises it (parallel.budgeted), a long track's workers grow further.
SCENERY_HD_GB = 3.6
# m: terrain under the roads lower than the road surface (fading out sideways, grading.apply with a negative lift).
# At 0 (road only 4 cm above) the sloping 2 m terrain triangles poked through the asphalt as green jags at the edge.
TERRAIN_SINK = 0.0         # (0.12 tested: the road looked too high and the jags stayed -> another cause)

# BeamNG material -> (AC surface or None for "no collision", our material)
SURFACE = {
    "road_asphalt_2lane": ("1ROAD", "asphalt"), "italy_cobblestone": ("1ROAD", "cobble"),
    "gutter1": ("1ROAD", "concrete"), "m_metal_grid_drain": ("1ROAD", "concrete"),
    "line_white": (None, "paint"), "line_dashed_long": (None, "paint"), "crossing_white": (None, "paint"),
    # the name signs' lettering on buildings (buildings.LETTERS: the guide signs' letters materials, MATERIALS below)
    "bne_guide_letters": (None, "bne_guide_letters"), "bne_guide_letters_black": (None, "bne_guide_letters_black"),
    "sidewalk1": ("1ROAD", "sidewalk"), "tactile_indicator": ("1ROAD", "sidewalk"), "curbs": ("1KERB", "kerbstone"),
    "bne_bld_facade": ("1WALL", "plaster"), "bne_bld_shop": ("1WALL", "plaster2"), "bne_bld_siding": ("1WALL", "plaster"),
    "bne_bld_panel": ("1WALL", "plaster"), "bne_bld_metalwall": ("1WALL", "concrete"), "bne_bld_stone": ("1WALL", "bricks"),
    "bne_bld_roof_slate": ("1WALL", "roof"), "bne_bld_roof_metal": ("1WALL", "roof"), "bne_bld_roof_flat": ("1WALL", "concrete"),
    "bne_tunnel_stone": ("1WALL", "concrete"), "bne_tunnel_stone_in": ("1WALL", "concrete"),
    "bne_tunnel_soil": ("1WALL", "grass"),      # tile ground material replaces grass in shape_material
    "bne_bridge_concrete": ("1WALL", "concrete"), "bne_wire": (None, "wire"),
    "bne_bridge_asphalt": ("1ROAD", "asphalt"),     # (road on bridges: as a wall you'd have crashed into it)
    "bne_tunnel_floor": ("1ROAD", "asphalt"),
    "bne_road_concrete": ("1ROAD", "concrete"),
    "bne_junction_rock": ("1GRAVEL", "rock"), "bne_junction_grass": ("1GRASS", "grass"),
    "bne_junction_dirt": ("1GRASS", "dirt"),
    "bne_bridge_underside": (None, "concrete"),
    "m_dirt_road": ("1GRAVEL", "dirt"),         # (OSM surface=gravel/unpaved/dirt: its own surface, less grip)
    "bne_bld_marble": ("1WALL", "concrete"),
    "bne_tunnel_inner": ("1WALL", "concrete"), "bne_tunnel_light": (None, "paint"),
    # (not FALLBACK: tram rails in the road would be walls)
    "road_gravel": ("1GRAVEL", "dirt"), "road_tramline": ("1ROAD", "asphalt"),
    "bne_rail_ballast": ("1GRAVEL", "ballast"), "bne_rail_ballast_grown": ("1GRAVEL", "ballast"),
    "bne_rail_ballast_weedy": ("1GRAVEL", "ballast"),
    "bne_rail_sleeper": (None, "wood"), "bne_rail_sleeper_old": (None, "wood"),    # (flat on the gravel)
    "bne_rail_steel": (None, "rail"), "bne_rail_steel_old": (None, "rail"),
    "bne_bld_brick": ("1WALL", "bricks"), "bne_bld_office": ("1WALL", "plaster2"),
    "bne_truss_steel": ("1WALL", "rail"),
    "m_gm_concrete_plain": ("1WALL", "concrete"), "m_gm_metal_hotspotting": ("1WALL", "rail"),
    # (gravel edge on roads without kerbs, turn arrows, plaster walls; roadtex.py)
    "ECA_road_edge_dirt": (None, "edge_dirt"), "roadmarkings1": (None, "arrows"),
    "bne_bld_stucco": ("1WALL", "plaster"),
}
FALLBACK = ("1WALL", "concrete")
# Collision as in the BeamNG mod (mod/.../roads.lua: createWalk): "road" visual only (you drive on the terrain),
# "deck" (bridges, tunnel floor), "tunnel" (tubes, portals, retaining walls) and "rail" visible with collision; "walk"
# and "bld*" visible, their collision is the invisible copy "walkcol"/"bldcol" (without the copy they collide
# themselves); "wire" visual only.
COLLIDE = {"deck", "tunnel", "rail"}
COL_ONLY = {"walkcol": "1KERB", "bldcol": "1WALL"}      # invisible (obj_to_kn5: name "<prefix>_<x>col_...")
RENDER_ONLY = {"road", "wire"}


def collision_prefix(what, surf, data):
    """AC object prefix of a part of the tile (what) with the surface surf from SURFACE: driving surface, wall or
    "nocol" (visual only)."""
    if what in COL_ONLY:
        return COL_ONLY[what]
    base = what.rstrip("0123456789")            # (bld2, bld3 ...)
    if what in RENDER_ONLY or not surf:
        return "nocol"
    if base in ("walk", "bld", "rail") and f"{base}col" in data:
        return "nocol"
    return surf


def shape_material(bname, positions, uv, tile_material):
    """AC surface, material, object suffix and UVs for a source shape in one ground tile. Pure.

    A tunnel's soil cap shares the tile's baked ground and HD masks. Its source UVs repeat BeamNG grass every metre,
    so sample the tile texture at the same world phase as the surrounding terrain instead.
    """
    surf, mat = SURFACE.get(bname, FALLBACK)
    if bname == "bne_tunnel_soil":
        return surf, tile_material, "cap", ground.phased_uv(positions[:, :2] / ground.TILE, (0, 0))
    return surf, mat, mat, uv


MATERIALS = {   # our material -> (texture or None, base colour)
    "asphalt": ("Asphalt031", (1, 1, 1)), "cobble": ("PavingStones151", (1, 1, 1)),
    "concrete": ("Concrete034", (1, 1, 1)), "plaster": ("Plaster001", (1, 1, 1)),
    "plaster2": ("PaintedPlaster017", (1, 1, 1)), "bricks": ("Bricks108A", (1, 1, 1)),
    "roof": ("RoofingTiles013A", (1, 1, 1)), "grass": ("Grass005", (1, 1, 1)),
    "paint": (None, (0.9, 0.9, 0.9)), "wire": (None, (0.05, 0.05, 0.05)),
    "sidewalk": ("Concrete034", (1, 1, 1)), "kerbstone": ("Concrete034", (1, 1, 1)),
    "dirt": ("Ground037", (1, 1, 1)), "ballast": ("Gravel043", (1, 1, 1)),
    "wood": (None, (0.36, 0.27, 0.2)), "rail": (None, (0.42, 0.4, 0.38)),
    "water": ("@water", (1, 1, 1)), "foam": ("@foam", (1, 1, 1)),    # comic water (water.make_textures)
    "props": ("@props", (1, 1, 1)),             # street furniture (propsmesh.make_atlas)
    "lamp_glass": ("@props", (1, 1, 1)),        # the street lamps' glass: CSP finds the lamps by it (make_track_folder.EXT_CONFIG)
    fences.MATERIAL: ("@fences", (1, 1, 1)),    # fences, walls, hedges (fences.make_atlas)
    leisure.MATERIAL: ("@leisure", (1, 1, 1)),  # pools, playgrounds, graves, silos, masts (leisure.make_atlas)
    "edge_dirt": ("@edge", (1, 1, 1)), "arrows": ("@arrows", (1, 1, 1)),     # (roadtex.py)
    "rock": ("@rock", (1, 1, 1)),               # boulders (rocks.py): the ground's comic rock
}
for _g in list(groundcover.CLASS_MAT.values()) + [f"gc_field{k}" for k in range(groundcover.FIELD_VARIANTS)]:
    if _g != "gc_field":
        MATERIALS[_g] = ("@gc", (1, 1, 1))      # comic ground (groundcover.make_textures)
# Buildings in BeamNG.Earth's colours: its
# building mesh carries each building's colour as vertex colours, a tint from its tables (buildings.LOOKS: plaster,
# paints, stucco, siding, wood, stone, roofs by region, OSM's building:colour) times a hashed brightness (JITTER).
# AC has no vertex colours: each material of BLD_KINDS gets a texture per colour of its table (BLD_PALETTES), a
# building the nearest one, and its jitter one of FACADE_LEVELS brightness levels (bld_split).
# BeamNG material -> (our kind, texture px)
BLD_KINDS = {buildings.FACADE: ("fac", 1024), buildings.SHOP: ("shp", 1024), buildings.OFFICE: ("off", 512),
             buildings.SIDING: ("sid", 512), buildings.STUCCO: ("stu", 512), buildings.PANEL: ("pnl", 512),
             buildings.METALWALL: ("mtw", 512), buildings.STONE: ("stw", 512), buildings.BRICK_WALL: ("brw", 512),
             buildings.ROOF_SLATE: ("rsl", 512), buildings.ROOF_SHINGLE: ("rsh", 512),
             buildings.ROOF_METAL: ("rme", 512), buildings.ROOF_FLAT: ("rfl", 512)}

BLD_KINDS.update({mat: (kind, 512) for kind, mat in buildings.SURFACE_MATERIALS.items()})

def _palette(mat):
    """The colours BeamNG.Earth gives material mat (buildings.LOOKS), each once, in table order."""
    out = []
    for m, c in buildings.LOOKS.values():
        c = tuple(round(float(v), 3) for v in c)
        if m == mat and c not in out:
            out.append(c)
    return out or [(1.0, 1.0, 1.0)]


BLD_PALETTES = {kind: np.asarray(_palette(mat), np.float64) for mat, (kind, _px) in BLD_KINDS.items()}
for _kind, _pal in BLD_PALETTES.items():         # buildings <kind>_CC_L (L: brightness in the kn5)
    for _c in range(len(_pal)):
        for _l in range(3):
            MATERIALS[f"{_kind}_{_c:02d}_{_l}"] = (f"@bld:{_kind}:{_c}", (1, 1, 1))
# Road signs from BeamNG.Earth's sign tiles (signstream.py, signs_<aid>_<tx>_<ty>.json: speed limits everywhere in the
# region's style, town signs, the US's guide signs, exits, mile markers and merge signs): its materials are solid colours
# (baseColorFactor, linear: to sRGB here) and the lettering, a colour cut out by the letters' opacity map (alpha test).
ROADSIDE = os.path.join(ROOT, "assets", "roadside")
SIGN_KINDS = ("exits", "mileposts", "merges", "speeds", "towns")


def _srgb(c):
    c = max(0.0, min(1.0, float(c)))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


SIGN_LETTERS = {}                               # letters material -> sRGB colour (its texture: @letters)
for _f in ("exit.materials.json", "merge.materials.json"):
    with open(os.path.join(ROADSIDE, _f), encoding="utf-8") as _fh:
        for _name, _m in json.load(_fh).items():
            _st = (_m.get("Stages") or [{}])[0]
            _rgb = tuple(round(_srgb(v), 3) for v in _st.get("baseColorFactor", (1, 1, 1))[:3])
            if _st.get("opacityMap"):
                SIGN_LETTERS[_name] = _rgb
                MATERIALS[_name] = ("@letters", (1, 1, 1))
            else:
                MATERIALS[_name] = (None, _rgb)
# colour factors per texture (the meadow looked glaring yellow-green in AC)
TINT = {"grass": (0.72, 0.82, 0.62)}
# texture darkened (factor): Concrete034 looked almost white on pavements in AC
DARKEN = {"sidewalk": 0.55, "kerbstone": 0.7}


def shutters_for_anchor(lat, lon):
    """Whether the style at the track anchor paints shutters onto the shared plaster sheet. Pure."""
    return buildings.region_style(lat, lon).shutters


def shared_shell_xy(chunks, origin):
    """World XY of a shared vault's CDAE vertices which meet its physical floor and roof cut. Pure."""
    import roadmesh
    xy = set()
    shared = [c for c in chunks if c.get("outer_rows")]
    for (left, right, _, _, _, z), c in roadmesh.ribbon_pairs(shared):
        local = roadmesh.tube_rows(left, right, z, c, origin)[0][:,:,:2]
        # CDAE stores the tile-local coordinates as float32 before shape_parts adds the tile origin.
        world = local.astype(np.float32).astype(np.float64) + np.asarray(origin)[:2]
        xy.update(map(tuple, world.reshape(-1, 2)))
    return xy


_TEMPS = itertools.count()      # (Obj temp names within one process)


class Obj:
    """OBJ writer; positions in ENU (x east, y north, z up). Faces with relative (negative) indices as in the OBJ
    standard: the worker processes' tile part files can simply be concatenated."""

    def __init__(self, path, header=True, temp=False):
        """temp: written beside path (path.<pid>-<n>.tmp), which it takes only in close: a scenery tile run again after a
        failed attempt (parallel.budgeted) never finds that attempt's lines in its file, nor a buffer of it flushed late."""
        self.path = path
        self.listed = objectlist.TileList()    # (the tile's single objects)
        self.problems = []
        self.temp = f"{path}.{os.getpid()}-{next(_TEMPS)}.tmp" if temp else None   # (an attempt run again in the
                                                                                    # same process: its own name)
        self.f = open(self.temp or path, "w", encoding="utf-8")
        if header:
            self.f.write("mtllib track.mtl\n")
        self.nv = 0
        self.objects = 0
        self.editor = None
        self.mesh_facts = []
        self.source_ownership = {}

    def add(self, name, mat, P, UV, T, N=None, owners=None, source_ids=None, exact_xy=None, first_part=0):
        """N: normals per vertex (ENU) or None (obj_to_kn5 makes them). owners: whose each triangle is, a number from self.listed
        or -1 for no one's."""
        fault = objectlist.problem(name, owners is not None)
        if fault and os.environ.get(objectlist.STRICT):
            raise ValueError(fault)
        if fault:
            self.problems.append(fault)
        if owners is not None:
            self.listed.note(name, owners)
        if source_ids is not None and len(source_ids) != len(T):
            raise ValueError("Deck face ownership does not match its triangles")
        if self.editor is not None and len(T):
            used = P[np.unique(T)]
            bounds = np.c_[used[:, 0], used[:, 2], -used[:, 1]]
            fact_name = f"{name}_{first_part}" if first_part else name
            self.mesh_facts.append({"name": fact_name, "material": mat, "role": objectlist.kind_of(name),
                                    "bounds": [bounds.min(0).round(3).tolist(), bounds.max(0).round(3).tolist()],
                                    "triangles": len(T)})
        # AC duplicates wall faces for two-sided collision. Keep each bridge-concrete OBJ part
        # within one KN5 node so its source ID span stays aligned with the final triangles.
        step = MAX_VERTS // (6 if name.startswith("1WALL_deck_") else 3)
        for s in range(0, len(T), step):
            t = T[s:s + step]
            used, inv = np.unique(t.ravel(), return_inverse=True)
            p, uv, t = P[used], UV[used], inv.reshape(-1, 3) - len(used)
            number = first_part + s // step
            part = f"{name}_{number}" if number else name
            if source_ids is not None:
                labels = source_ids[s:s + len(t)]
                if name.startswith("1WALL_deck_"):
                    labels = np.r_[labels, labels]
                starts = np.r_[0, np.flatnonzero(labels[1:] != labels[:-1]) + 1]
                self.source_ownership[part] = [[labels[a], int(b - a)]
                                               for a, b in zip(starts, np.r_[starts[1:], len(labels)])]
            self.f.write(f"o {part}\nusemtl {mat}\n")
            if "_deck_" in name or "_ground_" in name:
                # KN5 stores float32. Preserve the shared banked edge and its subdivisions
                # through OBJ conversion, including very narrow junction triangles.
                self.f.write("".join(f"v {x:.9g} {z:.9g} {-y:.9g}\n" for x, y, z in p.astype(np.float32)))
            elif exact_xy:
                # Match the adjoining deck's float32 conversion on the shared shell.
                # Other objects in this material batch keep their own export precision.
                self.f.write("".join(f"v {a:.9g} {c:.9g} {-b:.9g}\n" if (x,y) in exact_xy else
                                     f"v {x:.3f} {z:.3f} {-y:.3f}\n"
                                     for (x,y,z),(a,b,c) in zip(p,p.astype(np.float32))))
            else:
                self.f.write("".join(f"v {x:.3f} {z:.3f} {-y:.3f}\n" for x, y, z in p))
            self.f.write("".join(f"vt {u:.4f} {v:.4f}\n" for u, v in uv))
            if N is None:
                self.f.write("".join(f"f {a}/{a} {b}/{b} {c}/{c}\n" for a, b, c in t))
            else:
                self.f.write("".join(f"vn {x:.3f} {z:.3f} {-y:.3f}\n" for x, y, z in N[used]))
                self.f.write("".join(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}\n" for a, b, c in t))
            self.nv += len(p)
            self.objects += 1
        return first_part + (len(T) + step - 1) // step

    def close(self):
        self.f.close()
        if self.temp:
            os.replace(self.temp, self.path)
        self.listed.save(self.path)


REPLACED_BUILDING = -2  # visual, collision and door geometry supplied by the mapped station model


def _buildings_listed(objects, data, shapes, tiles_dir, station_rings=()):
    """The tile's buildings and their signs as new objects: ({what: the owner of each vertex of that shape}, {building's number: object}).
    shapes: [(what, its parts)], data: the tile's road data. A shape without its file beside it (buildings.write_objects): as a
    track built before them."""
    sides = {what: objectlist.load_side(os.path.join(tiles_dir, os.path.basename(data[what]["shape"])))
             for what, parts in shapes if what.startswith("bld") and parts}
    numbers = {}
    for what, side in sides.items():
        x0, y0, _ = data[what]["pos"]
        for b in side.get("buildings", ()):
            if b.get("house"):
                details = dict(b.get("details", {}))
                if "footprint" in details:
                    ring = np.asarray(details["footprint"])
                    if station_rings and cableways.replaces_building(ring + [x0, y0], station_rings):
                        numbers[b["item"]] = REPLACED_BUILDING
                        continue
                    details["footprint"] = np.c_[ring[:, 0] + x0, -(ring[:, 1] + y0)].round(3).tolist()
                numbers[b["item"]] = objects.new("house", b["at"][0] + x0, b["at"][1] + y0, b["at"][2], details=details)
    owners = {}
    for what, parts in shapes:
        side = sides.get(what)
        if not side or not side.get("runs") or sum(n for _, n in side["runs"]) != len(parts[0][1]):
            continue
        P = parts[0][1]
        piece = np.repeat([k for k, _ in side["runs"]], [n for _, n in side["runs"]])
        vertex = np.full(len(P), -1, np.int64)
        for k, (item, kind) in enumerate(side["pieces"]):
            at = piece == k
            house = numbers.get(item, -1)
            if kind == "sign" and house >= 0 and at.any():
                mid = P[at].mean(axis=0)
                vertex[at] = objects.new("house sign", mid[0], mid[1], P[at, 2].min(), parent=house)
            else:
                vertex[at] = house
        owners[what] = vertex
    return owners, numbers


def _walls_listed(objects, data, shapes):
    """A tunnel shape's original walls as listed objects and vertex owners. Pure apart from objects.

    The recorded runs follow CDAE's remapped vertex order, preserving ownership through its material sorting,
    wall colour splitting, OBJ splitting and KN5's reversed wall faces.
    """
    records = data.get("tunnel", {}).get("objects", [])
    parts = next((parts for what, parts in shapes if what == "tunnel"), [])
    if not records or not parts:
        return {}
    runs = data["tunnel"].get("ownership", [])
    if not runs or sum(n for _, n in runs) != len(parts[0][1]) or any(n <= 0 or k < -1 or k >= len(records) for k, n in runs):
        raise ValueError("Invalid wall ownership in tunnel shape")
    numbers = [objects.new(r["kind"], *r["at"], details=r["details"]) for r in records]
    vertex = np.repeat([numbers[k] if k >= 0 else -1 for k, _ in runs], [n for _, n in runs])
    return {"tunnel": vertex}


def _wires_listed(objects, data, shapes, tiles_dir):
    """The tile's spans of wires as new objects: {"wire": the owner of each vertex of that shape}, or {}."""
    for what, parts in shapes:
        if what != "wire" or not parts:
            continue
        side = objectlist.load_side(os.path.join(tiles_dir, os.path.basename(data[what]["shape"])))
        if not side or sum(n for _, n in side["runs"]) != len(parts[0][1]):
            return {}
        numbers = []
        for span in side["spans"]:
            a, b = span["from"], span["to"]
            numbers.append(objects.new("power line", (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2))
            objects.spans[numbers[-1]] = [a, b, span["on"]]
        return {what: np.repeat([numbers[k] for k, _ in side["runs"]], [n for _, n in side["runs"]])}
    return {}


LEISURE_KINDS = {"nocol_pool": "pool", "nocol_play": "playground", "nocol_sport": "sports goal", "nocol_graves": "grave",
                 "1WALL_tower": "tower", "1WALL_fountain": "fountain"}


def _marked(objects, kind, mesh, starts):
    """Each object of mesh that starts at a vertex of starts as a new object, where it stands: whose each vertex is. Pure but for
    objects."""
    P, vertex = mesh[0], np.full(len(mesh[0]), -1, np.int64)
    for start, end in zip(starts, list(starts[1:]) + [len(P)]):
        if start < end:
            at = P[start:end]
            vertex[start:end] = objects.new(kind, at[:, 0].mean(), at[:, 1].mean(), at[:, 2].min())
    return vertex


def _marked_in_two(objects, kind, marks, first, second):
    """As _marked for objects in two meshes at once (a part of them with collision): marks [(vertices so far of first, of second)]. Whose
    each vertex is of each mesh."""
    meshes = [first, second]
    sizes = [0 if m is None else len(m[0]) for m in meshes]
    owners = [np.full(n, -1, np.int64) for n in sizes]
    for (a, b), (a_end, b_end) in zip(marks, marks[1:] + [tuple(sizes)]):
        points = [m[0][s:e] for m, s, e in zip(meshes, (a, b), (a_end, b_end)) if m is not None and s < e]
        if points:
            at = np.concatenate(points)
            number = objects.new(kind, at[:, 0].mean(), at[:, 1].mean(), at[:, 2].min())
            owners[0][a:a_end], owners[1][b:b_end] = number, number
    return owners


def _signs_listed(objects, kind, sort, P, side):
    """Each sign of a shape as a new object: whose each vertex is. sort: its stream (SIGN_KINDS). side: signstream.write_parts'; not
    there: no one's."""
    vertex = np.full(len(P), -1, np.int64)
    runs = (side or {}).get("runs")
    if not runs or sum(n for _, n in runs) != len(P):
        return vertex
    sign = np.repeat([k for k, _ in runs], [n for _, n in runs])
    for k in np.unique(sign):
        at = P[sign == k]
        vertex[sign == k] = objects.new(kind, at[:, 0].mean(), at[:, 1].mean(), at[:, 2].min(), sort=sort)
    return vertex


def _props_listed(objects, groups, rows, marks, solid, deco, glass, houses):
    """Each prop row that drew something as a new object, a door as its house's (its row says which: doors.doors; houses: {building's
    number on the tile: object}), a pole's lamp as that pole's (the same place); (the owner of each vertex of solid, of deco, of glass)."""
    solid_n, deco_n, glass_n = (0 if m is None else len(m[0]) for m in (solid, deco, glass))
    of_solid, of_deco, of_glass = np.full(solid_n, -1, np.int64), np.full(deco_n, -1, np.int64), np.full(glass_n, -1, np.int64)
    poles = {}
    for (k, a, b, c), (_, a_end, b_end, c_end) in zip(marks, marks[1:] + [(0, solid_n, deco_n, glass_n)]):
        if a == a_end and b == b_end and c == c_end:
            continue
        group, row = groups[rows[k][0]], rows[k]
        kind, (x, y, z) = propsmesh.kind_of(group), row[1:4]
        parent = -1
        if kind == "door" and len(row) > 8:
            parent = houses.get(row[8], -1)
        elif group == "polelamp":
            parent = poles.get((x, y), -1)
        number = objects.new(kind, x, y, z, parent=parent, sort=propsmesh.sort_of(group),
                             details={"asset": group, "parameters": row[4:], "source_index": k})
        if kind == "power pole":
            objects.poles[number] = [x, y, group]
            poles[(x, y)] = number
        of_solid[a:a_end], of_deco[b:b_end], of_glass[c:c_end] = number, number, number
    return of_solid, of_deco, of_glass


def shape_parts(path, pos):
    """(BeamNG material name, P, UV, T, vertex colours (n, 4) or None) per primitive of a .cdae, moved by pos.
    Per object only its finest level of detail: BeamNG.Earth's building tiles have two (buildings.write: the full mesh
    from 2700 px, a simplified one below), the game only ever shows one. Taking both, they lay on top of each other
    and the windows flickered."""
    s = cdae.read(path)
    names = [m["name"] for m in s["materials"]]
    n_obj, size, data = s["objects"]
    for k in range(n_obj):
        _, num, start = struct.unpack_from("<3i", data, k * size)
        # (Torque: an object's meshes by level of detail, the finest first; a pure collision shape has a null mesh, type
        # 4, as its visible level, then the collision mesh)
        m = next((m for m in s["meshes"][start:start + num] if m.get("type") == 0), None)
        if m is None:
            continue
        arr = cdae.mesh_arrays(m)
        P = arr["verts"].astype(np.float64) + np.asarray(pos, np.float64)
        UV = arr["tverts"].astype(np.float64)
        # Compiled Torque shapes store V down. OBJ uses V up; mesh_nodes converts that once to AC's V down.
        # Passing tverts through unchanged swapped the facade bands (four windows sampled on a five-bay wall).
        UV[:, 1] = 1.0 - UV[:, 1]
        n_col, _, col_data = m["colors"]
        C = np.frombuffer(col_data, np.uint8).reshape(-1, 4) if n_col == len(P) else None
        for start, count, mat in arr["primitives"]:
            T = arr["indices"][start:start + count].astype(np.int64).reshape(-1, 3)
            # BeamNG/Torque winds the front clockwise (measured: 0 % of the road normals pointing up), OBJ/FBX
            # counter-clockwise: flip them, else the normals point inwards (black houses)
            yield names[mat & 0x0FFFFFFF], P, UV, T[:, ::-1], C


FACADE_LEVELS = 3


def facade_material(key, kind="fac", colors=1):
    h = (int(key) * 2654435761) & 0xFFFFFFFF
    return f"{kind}_{h % colors:02d}_{(h // 97) % FACADE_LEVELS}"


def bld_split(P, T, C, kind):
    """{material: triangles} of a building material's triangles: each building's vertex colour to the nearest colour of
    the kind's palette (BLD_PALETTES; the brightness factor that fits best: BeamNG.Earth's jitter, 0.94-1.06) and
    that factor to a brightness level. Without vertex colours: a colour by position (12 m)."""
    pal = BLD_PALETTES[kind]
    if C is None:
        cen = P[T].mean(axis=1)
        keys = (np.floor(cen[:, 0] / 12).astype(np.int64) * 7919) ^ np.floor(cen[:, 1] / 12).astype(np.int64)
        out = {}
        for k in np.unique(keys):
            out.setdefault(facade_material(k, kind, len(pal)), []).append(T[keys == k])
        return {m: np.concatenate(ts) for m, ts in out.items()}
    c = np.asarray(C, np.float64)[T[:, 0], :3]
    if c.max() > 1.0:
        c = c / 255.0
    cols, inv = np.unique(np.round(c, 3), axis=0, return_inverse=True)
    f = (cols @ pal.T) / np.maximum((pal * pal).sum(axis=1), 1e-9)             # (colours, palette): best factor
    err = ((cols[:, None, :] - f[..., None] * pal[None]) ** 2).sum(axis=2)
    err += np.where((f < 0.85) | (f > 1.15), 1.0, 0.0)                       # (a factor beyond the jitter: unlikely)
    best = err.argmin(axis=1)
    fb = f[np.arange(len(cols)), best]
    level = np.where(fb < 0.98, 0, np.where(fb > 1.02, 2, 1))
    names = [f"{kind}_{int(i):02d}_{int(lv)}" for i, lv in zip(best, level)]
    out = {}
    for j, name in enumerate(names):
        out.setdefault(name, []).append(T[inv.ravel() == j])
    return {m: np.concatenate(ts) for m, ts in out.items()}


def bld_texture(kind, color, shutters, px):
    """The comic texture of a building material in one colour (facades.py)."""
    from PIL import Image
    src = lambda name: Image.open(glob.glob(os.path.join(TEX_SRC, name, "*_Color.jpg"))[0])   # noqa: E731
    color = tuple(float(v) for v in color)
    if kind in buildings.SURFACE_MATERIALS or kind == "rsh":
        from scenery import building_surfaces
        return building_surfaces.texture(kind, color, px)
    if kind == "fac":
        img = facades.sheet(facades.plaster(src("Plaster001"), color), color, shutters)
    elif kind == "shp":
        img = facades.shopfront(facades.plaster(src("Plaster001"), color))
    elif kind == "off":
        img = facades.curtain(color)
    elif kind == "sid":
        img = facades.boards(facades.plaster(src("Plaster001"), color))
    elif kind == "stu":
        img = facades.plaster(src("Plaster001"), color)
    elif kind == "pnl":
        img = facades.tinted(src("Concrete034"), [v * 0.85 for v in color], 3.0)
    elif kind == "mtw":
        img = facades.ribbed(color)
    elif kind == "stw":
        img = facades.tinted(src("Bricks108A"), [v * 0.8 for v in color], 1.0)
    elif kind == "brw":
        img = facades.brickwall(color)
    elif kind == "rsl":
        img = facades.tinted(src("RoofingTiles013A"), [v * 0.75 for v in color], 1.0)
    elif kind == "rme":
        img = facades.ribbed(color, step=96, vertical=False)
    else:                       # rfl: flat roofs
        img = facades.tinted(src("Concrete034"), [v * 0.72 for v in color], 3.0)
    return img.convert("RGB").resize((px, px))


# Walls: BeamNG.Earth tints them itself (mod/.../tunnel.materials.json, baseColorFactor): portals and retaining walls
# ashlar (0.92/0.86/0.80), darker in flat vaults (0.50/0.47/0.44), the tunnel tube dark concrete (0.36/0.33/0.29),
# bridges concrete (0.82/0.80/0.77). Untinted Concrete034 (mean 0.72, hardly any structure) was glaring white in AC.
# So tinted like that, and like the facades each connected part (a portal, a wall, a bridge) gets one of WALL_TONES
# tones in FACADE_LEVELS brightness levels.
WALL_SOURCE = {"bne_tunnel_stone": "stn", "bne_tunnel_stone_in": "sti", "bne_tunnel_inner": "tub",
               "bne_bridge_concrete": "con"}
CONCRETE_TONES = facades.CONCRETE_TONES
STONE_TONES = [(0.48, 0.48, 0.47), (0.58, 0.50, 0.38), (0.50, 0.45, 0.39), (0.52, 0.43, 0.38), (0.40, 0.38, 0.35),
               (0.60, 0.57, 0.52)]        # (granite, sandstone, warm, reddish, dark, limestone)
WALL_TONES = 6
# kind -> (template, contrast of its structure, tones, factor); Concrete034 has almost no structure (2 % deviation)
WALL_KINDS = {"con": ("Concrete034", 3.0, CONCRETE_TONES, 1.0), "tub": ("Concrete034", 3.0, CONCRETE_TONES, 0.55),
              "stn": ("Bricks108A", 1.0, STONE_TONES, 1.0), "sti": ("Bricks108A", 1.0, STONE_TONES, 0.55)}
WALL_TEX_PX = 512
for _kind in WALL_KINDS:                        # walls <kind>_TT_L (WALL_KINDS; L: brightness in the kn5)
    for _c in range(WALL_TONES):
        for _l in range(FACADE_LEVELS):
            MATERIALS[f"{_kind}_{_c:02d}_{_l}"] = (f"@wall:{_kind}:{_c}", (1, 1, 1))


def _pieces(P, T):
    """Number of the connected part per triangle (vertices at the same place, to 1 cm, count as connected)."""
    _, vid = np.unique(np.round(P * 100).astype(np.int64), axis=0, return_inverse=True)
    t = vid.ravel()[T]
    lab = np.arange(int(t.max()) + 1)
    while True:                 # (pass the smallest number along the triangles, then let the pointers jump)
        new = lab.copy()
        np.minimum.at(new, t.ravel(), np.repeat(lab[t].min(axis=1), 3))
        new = new[new]
        if np.array_equal(new, lab):
            return lab[t[:, 0]]
        lab = new


def wall_split(P, T, kind):
    """{material: triangles} of the wall triangles, one tone and one brightness per connected part (by the position of
    its centre, to 1 m: the same on every build)."""
    piece = _pieces(P, T)
    out = {}
    for p in np.unique(piece):
        t = T[piece == p]
        c = np.floor(P[np.unique(t)].mean(axis=0)).astype(np.int64)
        key = (int(c[0]) * 73856093) ^ (int(c[1]) * 19349663) ^ (int(c[2]) * 83492791)
        out.setdefault(facade_material(key, kind, WALL_TONES), []).append(t)
    return {m: np.concatenate(ts) for m, ts in out.items()}


def write_mtl(path, tex_dir, ground_mats=(), shutters=False):
    """Every material gets a texture: ksEditor aborts the export on a material without txDiffuse ("NULL TEXTURE ON
    MATERIAL ... EXPORT FAILED"); single-colour materials get a small PNG of their colour."""
    from PIL import Image
    os.makedirs(tex_dir, exist_ok=True)
    made = set()                            # (wall textures: once per file, the 3 brightness levels share it)
    with open(path, "w", encoding="utf-8") as f:
        for name in ground_mats:            # (terrain texture per tile, ground.build)
            f.write(f"newmtl {name}\nKd 1 1 1\nmap_Kd textures/{name}.jpg\n\n")
        for name, (tex, kd) in MATERIALS.items():
            f.write(f"newmtl {name}\nKd {kd[0]} {kd[1]} {kd[2]}\n")
            if tex == "@props":
                propsmesh.make_atlas(os.path.join(tex_dir, "props.png"))
                f.write("map_Kd textures/props.png\n\n")
            elif tex == "@letters":           # sign lettering: the colour, alpha the letters' opacity map
                png = os.path.join(tex_dir, f"{name}.png")
                alpha = Image.open(os.path.join(ROADSIDE, "sign_letters_o.data.png")).convert("L")
                # Glyph UVs use the same engine convention as other meshes. The KN5 writer negates V;
                # flipping this atlas again makes the exported glyphs sample transparent space.
                Image.merge("RGBA", (*Image.new("RGB", alpha.size,
                                                tuple(int(v * 255) for v in SIGN_LETTERS[name])).split(), alpha)).save(png)
                f.write(f"map_Kd textures/{name}.png\n\n")
            elif tex == "@leisure":
                leisure.make_atlas(os.path.join(tex_dir, "leisure.png"))
                f.write("map_Kd textures/leisure.png\n\n")
            elif tex == "@fences":
                fences.make_atlas(os.path.join(tex_dir, "fences.png"))
                f.write("map_Kd textures/fences.png\n\n")
            elif tex in ("@edge", "@arrows"):
                filename = "edge_dirt_matte.png" if tex == "@edge" else f"{name}.png"
                png = os.path.join(tex_dir, filename)
                if not os.path.exists(png):
                    if tex == "@edge":
                        roadtex.make_edge(png, scale=4 if ground.TEX_PX > 2048 else 1)
                    else:
                        roadtex.make_arrows(png)
                f.write(f"map_Kd textures/{filename}\n\n")
            elif tex in ("@gc", "@rock"):
                if not os.path.exists(os.path.join(tex_dir, "gc_meadow.png")):
                    groundcover.make_textures(tex_dir)
                f.write(f"map_Kd textures/{'gc_rock' if tex == '@rock' else name}.png\n\n")
            elif tex in ("@water", "@foam"):
                if not os.path.exists(os.path.join(tex_dir, "water.png")):
                    water.make_textures(os.path.join(tex_dir, "water.png"), os.path.join(tex_dir, "foam.png"))
                f.write(f"map_Kd textures/{tex[1:]}.png\n\n")
            elif tex and tex.startswith("@bld:"):
                _, kind, c = tex.split(":")
                fname = f"bld_{kind}_{int(c):02d}.jpg"
                if fname not in made:           # (once per file: the 3 brightness levels share it)
                    made.add(fname)
                    px = next(px for k, px in BLD_KINDS.values() if k == kind)
                    bld_texture(kind, BLD_PALETTES[kind][int(c)], shutters, px).save(
                        os.path.join(tex_dir, fname), quality=90)
                f.write(f"map_Kd textures/{fname}\n\n")
            elif tex and tex.startswith("@wall:"):
                _, kind, c = tex.split(":")
                fname = f"wall_{kind}_{int(c):02d}.jpg"
                if fname not in made:           # tinted concrete or stone (WALL_KINDS)
                    made.add(fname)
                    src, contrast, tones, k = WALL_KINDS[kind]
                    src = glob.glob(os.path.join(TEX_SRC, src, "*_Color.jpg"))[0]
                    facades.tinted(Image.open(src), [v * k for v in tones[int(c)]], contrast, WALL_TEX_PX).save(
                        os.path.join(tex_dir, fname), quality=90)
                f.write(f"map_Kd textures/{fname}\n\n")
            elif tex and name in TINT:
                src = glob.glob(os.path.join(TEX_SRC, tex, "*_Color.jpg"))[0]
                a = np.asarray(Image.open(src).convert("RGB"), np.float32) * np.asarray(TINT[name])
                Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(os.path.join(tex_dir, f"{name}.jpg"),
                                                                           quality=92)
                f.write(f"map_Kd textures/{name}.jpg\n\n")
            elif name == "asphalt":     # SD matches the terrain's road sampling; HD retains the original source.
                fname = "asphalt_ground.jpg"
                src, rep, bright = ground.ROAD_LOOKS[ground.DECK_LOOK]
                px = roadtex.SURFACE_PX if ground.TEX_PX > 2048 else int(round(rep / (ground.TILE / ground.TEX_PX)))
                a = ground._texture(os.path.join(tex_dir, f"{src}.png"), px)     # (roadtex.make_surfaces)
                Image.fromarray(np.clip(a * bright, 0, 255).astype(np.uint8)).save(
                    os.path.join(tex_dir, fname), quality=95)
                f.write(f"map_Kd textures/{fname}\n\n")
            elif tex and name in DARKEN:
                src = glob.glob(os.path.join(TEX_SRC, tex, "*_Color.jpg"))[0]
                img = Image.open(src).convert("RGB")
                img.point(lambda v, k=DARKEN[name]: int(v * k)).save(os.path.join(tex_dir, f"{name}.jpg"), quality=92)
                f.write(f"map_Kd textures/{name}.jpg\n\n")
            elif tex:
                src = glob.glob(os.path.join(TEX_SRC, tex, "*_Color.jpg"))[0]
                shutil.copy2(src, os.path.join(tex_dir, f"{tex}.jpg"))
                f.write(f"map_Kd textures/{tex}.jpg\n\n")
            else:
                rgb = tuple(int(round(c * 255)) for c in kd)
                Image.new("RGB", (16, 16), rgb).save(os.path.join(tex_dir, f"solid_{name}.png"))
                f.write(f"map_Kd textures/solid_{name}.png\n\n")
        seating.write_textures(tex_dir, f)


_ctx = {}                       # per worker process: anchor, terrain, vegetation (_init_scenery)


@functools.lru_cache(maxsize=16)
def _tile_footprints(path):
    """(outline, class) of the buildings as drawn of a road tile's JSON (roads.write_tile's "footprints" and
    "footprint_cls"), () without them."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return ()
    rings, cls = data.get("footprints") or (), data.get("footprint_cls") or ()
    return tuple((np.asarray(r, np.float64).reshape(-1, 2), cls[k] if k < len(cls) else "")
                 for k, r in enumerate(rings))


def _footprints(tiles_dir, aid, tx, ty):
    """(outlines, classes) of the buildings as drawn of tile (tx, ty) and its eight neighbours (a house across the
    tile's edge; the parked cars' density reaches cars.DENSITY_R_M round a spot)."""
    got = [b for dx in (-1, 0, 1) for dy in (-1, 0, 1)
           for b in _tile_footprints(os.path.join(tiles_dir, f"roads_{aid}_{tx + dx}_{ty + dy}.json"))]
    return [r for r, _ in got], [c for _, c in got]


@functools.lru_cache(maxsize=64)
def _tile_parking(path):
    """Accepted parking rows from one road tile, or () where that tile was not built."""
    try:
        with open(path, encoding="utf-8") as stream:
            return tuple(tuple(row) for row in json.load(stream).get("park", ()))
    except (OSError, ValueError):
        return ()


def _nearby_parking(tiles_dir, aid, tx, ty, rings=()):
    """Accepted parking rows in this tile and its eight neighbours, clear of finished building rings. Pure
    apart from reading the road tiles. A bay centred across a tile seam still occupies ground on this side."""
    spots = [row for dx in (-1, 0, 1) for dy in (-1, 0, 1)
             for row in _tile_parking(os.path.join(tiles_dir, f"roads_{aid}_{tx + dx}_{ty + dy}.json"))]
    return parking.clear_of_buildings(spots, rings)


def to_treefx(listed, items, wet, zone, country=None):
    """The items' trees and bushes (trees.tile_items' rows) into listed.treefx as CSP TreeFX trees (trees.placements); rocks
    stay for rocks.meshes."""
    listed.treefx += trees.placements(items, wet, zone, country)


def _init_scenery(tiles_dir, tex_dir):
    _terrain_borders.cache_clear()
    _structure_tile.cache_clear()
    _deck_floors.cache_clear()
    with open(os.path.join(tiles_dir, "anchor.json"), encoding="utf-8") as f:
        anc = json.load(f)
    blockworker._s = blockworker._State(os.path.join(ROOT, "cache"), offline=False, roads=True, grading=True,
                                        road_widths=True, surface=True)
    g, _ = blockworker._s.anchor(anc["aid"], anc["lat"], anc["lon"])
    frame = geodesy.EnuFrame(anc["lat"], anc["lon"])
    dem = blockworker._s.dem

    def elev(la, lo):           # visible ground: levelled and lowered under the roads (TERRAIN_SINK)
        z = blockworker.ground(frame, la, lo, dem.sample(la, lo, anc["dem_zoom"]))
        return g.apply(la, lo, z, -TERRAIN_SINK) if g is not None else z

    def raw(la, lo):            # terrain without levelling (for the water level)
        return blockworker.ground(frame, la, lo, dem.sample(la, lo, anc["dem_zoom"]))

    pads = []                   # gas station forecourts of all tiles (generator._tile_job): asphalt in the ground
    for p in glob.glob(os.path.join(tiles_dir, "fuelpads_*.json")):
        with open(p, encoding="utf-8") as f:
            pads += [(sid, [(np.asarray(la), np.asarray(lo)) for la, lo in rings]) for sid, rings in json.load(f)]
    if pads:
        blockworker._s.surface.gas_pads = True
        blockworker._s.surface.add_fuel_pads(pads)
    walls = []                  # walls between two roads of all tiles (generator._tile_job): a tile's piece ends past its border
    for p in glob.glob(os.path.join(tiles_dir, "wallcuts_*.json")):
        with open(p, encoding="utf-8") as f:
            walls += json.load(f)
    stand_cuts = []
    for p in sorted(glob.glob(os.path.join(tiles_dir, "standcuts_*.json"))):
        with open(p, encoding="utf-8") as f:
            floors = np.asarray(json.load(f), np.float64).reshape(-1, 3, 3)
        if len(floors):
            stand_cuts.append((floors[:, :, :2].min((0, 1)), floors[:, :, :2].max((0, 1)), floors))
    veg = vegetation.Vegetation(blockworker._s.md, os.path.join(ROOT, "cache"))
    veg.dem = dem               # (rocks by slope)
    _ctx["dry"] = dryness.load(tiles_dir) if anc.get("ground_quality", "sd") == "sd" else None
    _ctx.update(anc=anc, tiles={tuple(t) for t in anc["tiles"]}, tiles_dir=tiles_dir, frame=frame, elev=elev, raw=raw,
                veg=veg, g=g, tex_dir=tex_dir, walls=walls, stand_cuts=stand_cuts)


def main(tiles_dir=TILES, out_dir=OUT, log=print, progress=None):
    """OBJ from the tiles in tiles_dir (anchor.json), tile by tile in several processes: one part file each in
    out_dir/parts, the materials in out_dir/track.mtl; returns (objects, vertices, triangles, part files in tile
    order)."""
    with open(os.path.join(tiles_dir, "anchor.json"), encoding="utf-8") as f:
        anc = json.load(f)
    tiles = [tuple(t) for t in anc["tiles"]]
    parts_dir = os.path.join(out_dir, "parts")
    os.makedirs(parts_dir, exist_ok=True)
    parts = [os.path.join(parts_dir, f"t_{tx}_{ty}.obj") for tx, ty in tiles]
    tex_dir = os.path.join(out_dir, "textures")
    os.makedirs(tex_dir, exist_ok=True)
    groundcover.make_textures(tex_dir)      # (before the worker processes: they paint the terrain textures with them)
    roadtex.make_surfaces(tex_dir)          # (... and the roads)
    water.make_textures(os.path.join(tex_dir, "water.png"), os.path.join(tex_dir, "foam.png"))   # (... the streams)
    need = SCENERY_HD_GB if ground.TEX_PX >= 4096 else parallel.GB_PER_WORKER
    budget = system.free_ram_gb()
    n = parallel.workers(len(tiles), need)
    log(f"Scenery with {n} processes ...")
    objects, nv, tris, unknown = 0, 0, {}, set()
    printed = set()
    wall_panels = []
    if anc.get("ground_quality", "sd") == "sd":
        from scenery import farview
        boxes = farview._boxes(tiles)
        region = (*boxes[:, :2].min(axis=0) - farview.RADIUS_M, *boxes[:, 2:].max(axis=0) + farview.RADIUS_M)
        dryness.write(tiles_dir, tex_dir, anc, region, os.path.join(ROOT, "cache"), log)
    shutters = shutters_for_anchor(anc["lat"], anc["lon"])
    # (beside the workers: no worker reads what it makes, and after them its ~9 s were the whole machine waiting)
    part_of = dict(zip(tiles, parts))
    with ThreadPoolExecutor(1) as beside:
        mtl = beside.submit(write_mtl, os.path.join(out_dir, "track.mtl"), tex_dir,
                            [f"ground_{tx}_{ty}" for tx, ty in tiles], shutters=shutters)
        jobs = parallel.budgeted(tiles, n, budget, need, lambda m: parallel.pool(m, _init_scenery, (tiles_dir, tex_dir)),
                                 lambda ex, tile: ex.submit(_scenery_job, *tile, part_of[tile]), lambda res: res[-1],
                                 log)
        for k, (_tile, res) in enumerate(jobs, 1):
            o, v, t, u, msgs, textures, panels, _peak = res
            wall_panels.extend(panels)
            for name, raw in textures.items():
                if name not in printed:
                    with open(os.path.join(tex_dir, name + ".png"), "wb") as texture:
                        texture.write(raw)
                    printed.add(name)
            objects, nv = objects + o, nv + v
            for key, c in t.items():
                tris[key] = tris.get(key, 0) + c
            unknown |= u
            for m in msgs:
                log(m)
            if progress is not None:
                progress("scenery", k, len(tiles))
            if k == len(tiles) or k % max(1, len(tiles) // 20) == 0:
                log(f"Scenery: tile {k}/{len(tiles)}")
        mtl.result()
    for left in glob.glob(os.path.join(parts_dir, "*.tmp")):    # (attempts that failed: their tile was made again)
        try:
            os.remove(left)
        except OSError:
            pass                    # (harmless: nothing reads a .tmp)
    with open(os.path.join(out_dir, "track.mtl"), "a", encoding="utf-8") as f:
        for name in sorted(printed):
            f.write(f"newmtl {name}\nKd 1 1 1\nmap_Kd textures/{name}.png\n\n")
    spaced, blocked = buildscenery.finish_trees(parts, anc.get("tree_spacing_m", 0), wall_panels)
    if spaced:
        log(f"Tree spacing: {spaced:,} trees removed from build data")
    if blocked:
        log(f"Masonry: {blocked:,} intersecting tree or shrub placements removed")
    log(f"Scenery: {objects} objects, {nv:,} vertices")
    log("Triangles: " + ", ".join(f"{k} {v:,}" for k, v in tris.items()))
    if unknown:
        log(f"Unknown materials (used as wall/concrete): {sorted(unknown)}")
    return objects, nv, tris, parts


def _scenery_job(tx, ty, part_path):
    """_scenery_tile, repeated as a whole when a cache file (terrain, water) is locked, with this process's peak
    memory in GB (parallel.peak_gb, None if unknown) appended for parallel.budgeted."""
    return parallel.retry_locked(lambda: _scenery_tile(tx, ty, part_path)) + (parallel.peak_gb(),)


@functools.lru_cache(maxsize=24)
def _deck_floors(tiles_dir, aid, tx, ty):
    """Actual CDAE top triangles of this tile, shared by the ground and junction cuts."""
    from scenery import structurecut
    deck = os.path.join(tiles_dir, f"deck_{aid}_{tx}_{ty}.cdae")
    x, y, _, _ = roadsmod.tile_bbox(tx, ty)
    parts = shape_parts(deck, (x, y, 0)) if os.path.isfile(deck) else ()
    return structurecut.volumes(parts, ())


@functools.lru_cache(maxsize=24)
def _structure_tile(tiles_dir, aid, tx, ty):
    """Clearance, junction mesh and owners, and ground-paint end rows in anchor coordinates."""
    import roadmesh
    from scenery import roadpaint, structurecut
    floors, heads, depths, lays = _deck_floors(tiles_dir, aid, tx, ty)
    metadata = os.path.join(tiles_dir, f"roads_{aid}_{tx}_{ty}.json")
    data = {}
    if os.path.isfile(metadata):
        with open(metadata, encoding="utf-8") as f:
            data = json.load(f)
    joins = list(data.get("deck", {}).get("joins", ()))
    chunks = data.get("editor", {}).get("chunks", ())
    tunnel_chunks = [c for c in chunks if c.get("tunnel")]
    tubes, tube_heads, tube_depths, tube_lays = structurecut.volumes((), tunnel_chunks)
    x, y, _, _ = roadsmod.tile_bbox(tx, ty)
    terminals = []
    portals = structurecut.portal_edges(tunnel_chunks, (x, y, 0.), terminals)
    parts = []
    pad_owners = {}
    junctions = data.get("junctions")
    if junctions:
        # The other arm can be drawn by a neighbouring road tile. Only completed
        # tops know its real bank, median width and trim at the fork.
        neighbours = [_deck_floors(tiles_dir, aid, tx+dx, ty+dy)[0]
                      for dx in (-1,0,1) for dy in (-1,0,1)]
        x, y, _, _ = roadsmod.tile_bbox(tx, ty)
        mesh = roadmesh.deck([], (x, y, 0.), pads=junctions, occupied=np.concatenate(neighbours),
                             joins=joins, pad_owners=pad_owners)
        if mesh is not None:
            p, t, uv, mats, indices = mesh
            p = p.astype(np.float32).astype(np.float64) + (x, y, 0.)
            parts = [(mat, p, uv, t[indices == i], None) for i, mat in enumerate(mats) if (indices == i).any()]
            pad, pad_heads, pad_depths, pad_lays = structurecut.volumes(parts, (), pad_owners)
            floors, heads = np.concatenate([floors, pad]), np.concatenate([heads, pad_heads])
            depths, lays = np.concatenate([depths, pad_depths]), np.concatenate([lays, pad_lays])
    return (np.concatenate([floors, tubes]), np.concatenate([heads, tube_heads]),
            np.asarray(joins, np.float64).reshape(-1, 2, 3), np.concatenate([depths, tube_depths]),
            np.concatenate([lays, tube_lays]), portals, terminals), parts, pad_owners, roadpaint.end_rows(chunks)


@functools.lru_cache(maxsize=8)
def _terrain_borders(tx, ty):
    """Original terrain faces incident to each edge of a neighbouring tile, including its wall cuts."""
    from scenery import structurecut
    anc, frame, raw = (_ctx[k] for k in ("anc", "frame", "raw"))
    state = blockworker._s
    depth, _, _ = water.water_tile(frame, state.md, raw, tx, ty, CELL)
    p, faces, _, _, _ = ground.terrain_mesh(frame, anc["aid"], tx, ty, _ctx["g"], state.dem,
        anc["dem_zoom"], depth, state.md, _ctx["walls"], print)
    box = roadsmod.tile_bbox(tx, ty)
    return {(j%2, at): p[structurecut.border_faces(p, faces, j%2, at)] for j, at in enumerate(box)}


def _adjacent_ground(tx, ty, tiles, volumes, approaches=None):
    """Terrain across a tile boundary where a structure can subdivide either incident cell."""
    box = roadsmod.tile_bbox(tx, ty)
    for i, (dx, dy) in enumerate(((-1,0), (0,-1), (1,0), (0,1))):
        if (tx+dx, ty+dy) not in tiles:
            continue
        axis, at = i%2, box[i]
        # The full-width approach can extend across this border even if its floor ends in the tile.
        road = approaches is not None and _touches_cut_buckets(approaches.reshape(-1, 3, 3), (), axis, at)
        if road or any(len(terminals) or _touches_cut_buckets(floors, joins, axis, at)
                       for floors, _, joins, _, _, _, terminals in volumes):
            yield axis, at, _terrain_borders(tx+dx, ty+dy)[axis, at]


def _stand_volume(tx, ty, cuts):
    """Local soil cuts under stands, including those whose footprint reaches from a farther tile. Pure."""
    box = np.asarray(roadsmod.tile_bbox(tx, ty))
    low, high = box[:2] - CELL, box[2:] + CELL
    near = [floors for lo, hi, floors in cuts if np.all((hi >= low) & (lo <= high))]
    if not near:
        return None
    floors = np.concatenate(near)
    # Like a laid bridge slab, the cut lowers soil to the underside and closes its boundary with a rim.
    return (floors, np.full((len(floors), 3), np.inf), np.empty((0, 2, 3)),
            np.full((len(floors), 3), buildings.STAND_CUT_DEPTH_M), np.ones(len(floors), bool), (), ())


def _touches_cut_buckets(floors, joins, axis, at):
    """Whether either row of terrain cells at the border shares the native cut's spatial buckets. Pure."""
    import fast
    bucket = fast._ef.STRUCTURE_BUCKET_M
    low, high = np.floor((at-CELL)/bucket), np.floor((at+CELL)/bucket)
    for geometry in (floors, joins):
        if len(geometry):
            coords = geometry[:, :, axis]
            if np.any((np.floor(coords.min(1)/bucket) <= high) & (np.floor(coords.max(1)/bucket) >= low)):
                return True
    return False


def _write_ground(obj, name, material, points, uv, faces, strips):
    """Write terrain faces and any asphalt strip as consecutive parts of the same physics surface."""
    from scenery import approachmesh
    points, uv, terrain, asphalt = approachmesh.split(points, uv, faces, strips)
    next_part = obj.add(name, material, points, uv, terrain)
    if len(asphalt):
        repeat = ground.ROAD_LOOKS[ground.DECK_LOOK][1]
        obj.add(name, "asphalt", points, points[:, :2]/repeat, asphalt, first_part=next_part)
    return len(terrain) + len(asphalt)


def _write_roadside_props(obj, tile, sites, surface, road, buildings, wet, road_footprints, country):
    """Write furniture and signs grouped by material, with object ownership and any printed textures."""
    groups, printed = {}, {}
    for site in sites:
        parts, textures = informationsigns.prepare(site, road_footprints, country) if site.tags is not None else (None, {})
        placed = seating.place(site, surface, road, buildings, wet, parts)
        if placed is None:
            continue
        printed.update(textures)
        key, pivot, meshes = placed
        number = obj.listed.new("street furniture", *pivot, sort=site.sort, details={"asset": key, "osm": site.source})
        group = "information" if site.tags is not None else "seating"
        for material, p, uv, faces, normals in meshes:
            groups.setdefault(("nocol", group, material), []).append((p, uv, faces, normals, number))
    return _write_owned_props(obj, tile, groups), printed


def _write_town_models(obj, tile, sites):
    """Write Austrian Blender signs at mapped poses, keeping the anchor, text and heading with every owner."""
    groups, printed = {}, {}
    for x, y, z, turn, name in sites:
        try:
            name = townsignasset.normalize_name(name)
        except ValueError:
            continue  # An invalid map label cannot prevent the other names on this tile from being printed.
        parts, artwork = townsignasset.printed_parts(name)
        printed.update(artwork)
        details = {"asset": townsignasset.KEY, "town_name": name, "turn": turn}
        number = obj.listed.new("town sign", x, y, z, sort="towns", details=details)
        # Local AC (east, up, south) through the Editor's exact heading into the OBJ writer's ENU.
        rotate = placement.turning(turn).T[:, [0, 2, 1]] * [1, -1, 1]
        for material, solid, p, uv, faces, normals in parts:
            key = ("1WALL" if solid else "nocol", "signs", material)
            groups.setdefault(key, []).append((p @ rotate + [x, y, z], uv, faces, normals @ rotate, number))
    return _write_owned_props(obj, tile, groups).get("signs", 0), printed


def _write_owned_props(obj, tile, groups):
    """Batch each physics prefix and material into one tile mesh, preserving per-face object ownership."""
    counts = {}
    for (prefix, group, material), parts in groups.items():
        points, uvs, faces, normals, numbers = zip(*parts)
        offsets = np.cumsum([0, *(len(p) for p in points[:-1])])
        indices = np.concatenate([t + offset for t, offset in zip(faces, offsets)])
        owners = np.repeat(numbers, [len(t) for t in faces])
        obj.add(f"{prefix}_{group}_{material}_{tile}", material, np.concatenate(points), np.concatenate(uvs),
                indices, np.concatenate(normals), owners=owners)
        counts[group] = counts.get(group, 0) + len(indices)
    return counts


def _scenery_tile(tx, ty, part_path):
    """Terrain, water, ground, roads, houses, furniture and trees of one tile into part_path (worker process);
    returns (objects, vertices, triangles per prefix, unknown materials, messages, printed textures)."""
    anc, tiles_dir, frame, elev, raw, veg = (_ctx[k] for k in ("anc", "tiles_dir", "frame", "elev", "raw", "veg"))
    obj = Obj(part_path, header=False, temp=True)
    obj.editor = editorinfo.Paint(part_path, tx, ty, min(2048, ground.TEX_PX))
    unknown, tris, msgs = set(), {}, []
    log = msgs.append
    depth, wmesh, fmesh = water.water_tile(frame, blockworker._s.md, raw, tx, ty, CELL)
    with open(os.path.join(tiles_dir, f"roads_{anc['aid']}_{tx}_{ty}.json"), encoding="utf-8") as f:
        data = json.load(f)
    rings, rclasses = _footprints(tiles_dir, anc["aid"], tx, ty)
    # Road tiles were made independently. Resolve parking against the completed neighbours before the
    # scene and its retained Editor source are written.
    data["park"] = parking.clear_of_buildings(data.get("park"), rings)
    plant_spots = _nearby_parking(tiles_dir, anc["aid"], tx, ty, rings)
    editor_chunks = data.get("editor", {}).get("chunks", [])
    kept_parking_lines, blocked_parking_lines = buildscenery.clear_covered_parking_lines(editor_chunks, rings)
    if "editor" in data:
        data["editor"]["chunks"] = kept_parking_lines
    shapes = [(what, list(shape_parts(os.path.join(tiles_dir, os.path.basename(v["shape"])), v["pos"])))
              for what, v in data.items() if isinstance(v, dict) and "shape" in v]
    # terrain like BeamNG.Earth's terrain block: looks and physics in one, roads as texture (ground.py)
    gmat = f"ground_{tx}_{ty}"
    # The centreline owns a road tile. An oblique end row or a wide pad can reach across its boundary.
    nearby = [_structure_tile(tiles_dir, anc["aid"], tx+dx, ty+dy) for dx in (-1,0,1) for dy in (-1,0,1)]
    volumes = [v for v, _, _, _ in nearby if len(v[0])]
    stand_volume = _stand_volume(tx, ty, _ctx.get("stand_cuts", ()))
    if stand_volume is not None:
        volumes.append(stand_volume)
    paint_rows = [row for _, _, _, rows in nearby for row in rows]
    _, junctions, pad_owners, _ = _structure_tile(tiles_dir, anc["aid"], tx, ty)
    if junctions:
        shapes.append(("deck_junction", junctions))
    approach_strips = []
    roadside = seating.sites(frame, blockworker._s.md, tx, ty, log)
    road_footprints = []
    P, UV, ggroups, _ = ground.build(frame, anc["aid"], tx, ty, _ctx["g"], blockworker._s.dem, anc["dem_zoom"],
                                     depth, blockworker._s.md, TEX_SRC, _ctx["tex_dir"],
                                     os.path.join(_ctx["tex_dir"], f"{gmat}.jpg"), log, _ctx["walls"],
                                     paint=obj.editor, dry=_ctx["dry"], volumes=volumes, paint_rows=paint_rows,
                                     approach_strips=approach_strips, road_footprints=road_footprints, left_hand=anc.get("rules", {}).get("left_hand", False),
                                     borders=lambda approaches: _adjacent_ground(tx, ty, _ctx["tiles"], volumes, approaches))
    parking_points = P  # The same finished road surface used for physics and for tyre contact.
    grid = P[:ground.LATTICE ** 2]      # (the terrain's lattice: where the cheap bushes stand, bushes.tile_items)
    for pre, T in ggroups.items():
        tris[pre] = _write_ground(obj, f"{pre}_ground_{tx}_{ty}", gmat, P, UV, T, approach_strips)
    if wmesh is not None:
        obj.add(f"nocol_water_{tx}_{ty}", "water", *wmesh)
        tris["water"] = tris.get("water", 0) + len(wmesh[2])
    if fmesh is not None:
        obj.add(f"nocol_foam_{tx}_{ty}", "foam", *fmesh)     # (own name: CSP filter nocol_water_? for the animation)
        tris["water"] = tris.get("water", 0) + len(fmesh[2])

    x0, y0, _, _ = roadsmod.tile_bbox(tx, ty)
    wet = None
    if depth is not None:
        def wet(x, y, d=depth, x0=x0, y0=y0):
            i = min(depth.shape[1] - 1, max(0, int(round((x - x0) / CELL))))
            j = min(depth.shape[0] - 1, max(0, int(round((y - y0) / CELL))))
            return d[j, i] > 0
    box = roadsmod.tile_bbox(tx, ty)
    lifts = list(cableways.near(frame, box))
    station_rings = cableways.terminal_rings(frame, lifts, _ctx["tiles"])
    vertex_owners, houses = _buildings_listed(obj.listed, data, shapes, tiles_dir, station_rings)
    vertex_owners.update(_wires_listed(obj.listed, data, shapes, tiles_dir))
    vertex_owners.update(_walls_listed(obj.listed, data, shapes))
    deck_runs = data.get("deck", {}).get("ownership")
    deck_vertices = None
    if deck_runs is not None:
        deck_vertices = np.repeat([road_id for road_id, _count in deck_runs],
                                  [count for _road_id, count in deck_runs])
        deck_parts = next((parts for what, parts in shapes if what == "deck"), [])
        if not deck_parts or len(deck_vertices) != len(deck_parts[0][1]):
            raise ValueError("Deck vertex ownership does not match its shape")
    road_runs = data.get("road", {}).get("ownership")
    road_faces = (np.repeat([road_id for road_id, _count in road_runs],
                            [count for _road_id, count in road_runs]) if road_runs is not None else None)
    shell_xy = shared_shell_xy(editor_chunks, data["tunnel"]["pos"]) if "tunnel" in data else None
    road_face_cursor = 0
    for what, parts_ in shapes:
        groups = {}
        vertex = vertex_owners.get(what)
        for bname, P, UV, T, C in parts_:
            source_ids = None
            if station_rings and what.startswith("bld") and vertex is not None:
                T = T[vertex[T[:, 0]] != REPLACED_BUILDING]
                if not len(T):
                    continue
            if what == "road" and road_faces is not None:
                source_ids = road_faces[road_face_cursor:road_face_cursor + len(T)]
                road_face_cursor += len(T)
                if len(source_ids) != len(T):
                    raise ValueError("Road face ownership does not match its shape")
            elif what == "deck" and deck_vertices is not None:
                source_ids = deck_vertices[T[:, 0]]
            elif what == "deck_junction" and bname in pad_owners:
                source_ids = np.asarray(pad_owners[bname])
            if what == "road" and bname == "line_white":
                original = T
                T = buildscenery.clear_covered_mark_mesh(P, T, blocked_parking_lines)
                if not len(T):
                    continue
                if source_ids is not None and len(T) != len(original):
                    kept = {tuple(face) for face in T}
                    source_ids = source_ids[[tuple(face) in kept for face in original]]
            if bname in BLD_KINDS:
                for mat, t in bld_split(P, T, C, BLD_KINDS[bname][0]).items():
                    groups.setdefault(("1WALL", mat, mat), []).append((P, UV, t, vertex, None))
                continue
            if bname in WALL_SOURCE:
                for mat, t in wall_split(P, T, WALL_SOURCE[bname]).items():
                    ids = deck_vertices[t[:, 0]] if what == "deck" and deck_vertices is not None else None
                    groups.setdefault((SURFACE[bname][0], mat, mat), []).append((P, UV, t, vertex, ids))
                continue
            if bname not in SURFACE:
                unknown.add(bname)
            surf, mat, tag, UV = shape_material(bname, P, UV, gmat)
            key = (surf, mat, tag)
            groups.setdefault(key, []).append((P, UV, T, vertex, source_ids))
        for (surf, mat, tag), parts in groups.items():
            P = np.concatenate([p for p, *_ in parts])
            UV = np.concatenate([uv for _, uv, *_ in parts])
            off = np.cumsum([0] + [len(p) for p, *_ in parts[:-1]])
            T = np.concatenate([t + o for (_, _, t, *_), o in zip(parts, off)])
            prefix = collision_prefix(what, surf, data)
            owners = np.concatenate([v for _p, _uv, _t, v, _s in parts])[T[:, 0]] if vertex is not None else None
            source_ids = (np.concatenate([ids for _p, _uv, _t, _v, ids in parts])
                          if all(ids is not None for _p, _uv, _t, _v, ids in parts) else None)
            obj.add(f"{prefix}_{what}_{tag}_{tx}_{ty}", mat, P, UV, T, owners=owners, source_ids=source_ids,
                    exact_xy=shell_xy if what=="tunnel" else None)
            tris[prefix] = tris.get(prefix, 0) + len(T)
    if road_faces is not None and road_face_cursor != len(road_faces):
        raise ValueError("Road face ownership has extra triangles")

    street_trees = []           # street furniture (propsmesh.py): poles/street lights/sign posts with collision
    if data.get("props"):
        try:
            marks = []
            rules = anc.get("rules", {})
            if REPLACED_BUILDING in houses.values():
                props = data["props"]
                props["items"] = [row for row in props["items"] if not (
                    len(row) > 8 and houses.get(row[8]) == REPLACED_BUILDING
                    and propsmesh.kind_of(props["groups"][row[0]]) == "door")]
            solid, deco, glass, street_trees = propsmesh.build(
                data["props"]["groups"], data["props"]["items"], marks,
                country=rules.get("country"), left_hand=rules.get("left_hand", False))
            of_solid, of_deco, of_glass = _props_listed(obj.listed, data["props"]["groups"], data["props"]["items"], marks, solid, deco, glass, houses)
            for name, material, mesh, vertex in ((f"1WALL_props_{tx}_{ty}", "props", solid, of_solid), (f"nocol_props_{tx}_{ty}", "props", deco, of_deco),
                                                 (f"nocol_props_glass_{tx}_{ty}", "lamp_glass", glass, of_glass)):
                if mesh is not None:
                    obj.add(name, material, *mesh, owners=vertex[mesh[2][:, 0]])
                    tris["props"] = tris.get("props", 0) + len(mesh[2])
            marks = []
            solid, deco = propsmesh.pylons(data["props"]["groups"], data["props"]["items"], marks)  # high-voltage pylons
            of_solid, of_deco, _ = _props_listed(obj.listed, data["props"]["groups"], data["props"]["items"], marks, solid, deco, None, houses)
            for prefix, mesh, vertex in (("1WALL", solid, of_solid), ("nocol", deco, of_deco)):
                if mesh is not None:
                    obj.add(f"{prefix}_pylon_{tx}_{ty}", "props", *mesh, owners=vertex[mesh[2][:, 0]])
                    tris["pylons"] = tris.get("pylons", 0) + len(mesh[2])
        except Exception as e:
            log(f"Street furniture, tile {tx},{ty}: {type(e).__name__}: {e}")
    if data.get("guardrails"):  # guardrails, concrete barriers, cable barriers (propsmesh.rails)
        try:
            ranges = []
            deco, col = propsmesh.rails(data["guardrails"]["groups"], data["guardrails"]["items"], ranges)
            # The KN5 merges every module of one tile/material. Keep each source row's two face spans
            # so the Editor can pick, move or delete a module and its collision without reconnecting meshes.
            data["guardrails"]["faces"] = ranges
            features = obj.editor.data["features"]
            data["guardrails"]["roads"] = [editorinfo.guardrail_roads(features, row, data["guardrails"]["groups"][int(row[0])], medians.MAX_GAP_M)
                                               for row in data["guardrails"]["items"]]
            data["guardrails"]["road_rule"] = 1
            for name, mesh in ((f"nocol_guardrail_{tx}_{ty}", deco), (f"1WALL_guardrailcol_{tx}_{ty}", col)):
                if mesh is not None:
                    obj.add(name, "props", *mesh)
                    tris["guardrail"] = tris.get("guardrail", 0) + len(mesh[2])
        except Exception as e:
            log(f"Guard rails, tile {tx},{ty}: {type(e).__name__}: {e}")
    printed = {}
    signs_json = os.path.join(tiles_dir, f"signs_{anc['aid']}_{tx}_{ty}.json")
    if os.path.exists(signs_json):  # road signs (generator._tile_job: blockworker.signs_tile), visual only like in BeamNG
        try:
            with open(signs_json, encoding="utf-8") as f:
                sdata = json.load(f)
            sgroups = {}
            for kind in SIGN_KINDS:
                if kind in sdata:
                    if kind == "towns" and "models" in sdata[kind]:
                        count, printed = _write_town_models(obj, f"{tx}_{ty}", sdata[kind]["models"])
                        tris["signs"] = tris.get("signs", 0) + count
                        continue
                    shape = os.path.join(tiles_dir, os.path.basename(sdata[kind]["shape"]))
                    vertex = None
                    for bname, P, UV, T, C in shape_parts(shape, sdata[kind]["pos"]):
                        if vertex is None:
                            vertex = _signs_listed(obj.listed, "town sign" if kind == "towns" else "road sign", kind, P,
                                                   objectlist.load_side(shape))
                        if bname not in MATERIALS:
                            unknown.add(bname)
                            continue
                        sgroups.setdefault(bname, []).append((P, UV, T, vertex))
            for mat, parts in sgroups.items():
                P = np.concatenate([p for p, _, _, _ in parts])
                UV = np.concatenate([uv for _, uv, _, _ in parts])
                off = np.cumsum([0] + [len(p) for p, _, _, _ in parts[:-1]])
                T = np.concatenate([t + o for (_, _, t, _), o in zip(parts, off)])
                owners = np.concatenate([v for *_, v in parts])[T[:, 0]]
                obj.add(f"nocol_signs_{mat}_{tx}_{ty}", mat, P, UV, T, owners=owners)
                tris["signs"] = tris.get("signs", 0) + len(T)
        except Exception as e:
            log(f"Road signs, tile {tx},{ty}: {type(e).__name__}: {e}")
    wall_panels = []
    try:                        # fences, walls and hedges from OSM (fences.py), standing on our ground
        marks = []
        grader = _ctx["g"]
        deco, col = fences.build(frame, blockworker._s.md, tx, ty, elev, blockworker._s.surface.urban,
                                 blockworker._s.widths, marks, open_tunnels=grader.open_tunnels if grader else None,
                                 wall_panels=wall_panels, grandstands=[r for r, cls in zip(rings, rclasses) if cls == "grandstand"])
        of_deco, of_col = _marked_in_two(obj.listed, "fence", marks, deco, col)
        for name, mesh, vertex in ((f"nocol_fence_{tx}_{ty}", deco, of_deco), (f"1WALL_fencecol_{tx}_{ty}", col, of_col)):
            if mesh is not None:
                obj.add(name, fences.MATERIAL, *mesh, owners=vertex[mesh[2][:, 0]])
                tris["fences"] = tris.get("fences", 0) + len(mesh[2])
        if data.get("props"):   # the substations' chain link (BeamNG.Earth powerlines.py)
            deco, col = fences.substation_fence(data["props"]["groups"], data["props"]["items"])
            for name, mesh in ((f"nocol_fence_sub_{tx}_{ty}", deco), (f"1WALL_fencecol_sub_{tx}_{ty}", col)):
                if mesh is not None:
                    obj.add(name, fences.MATERIAL, *mesh)
                    tris["fences"] = tris.get("fences", 0) + len(mesh[2])
    except Exception as e:
        log(f"Fences, tile {tx},{ty}: {type(e).__name__}: {e}")
    if data.get("fuel"):        # gas stations (BeamNG.Earth gasstations.py, propsmesh.fuel)
        try:
            marks = []
            solid, deco = propsmesh.fuel(data["fuel"], marks)
            of_solid, of_deco = _marked_in_two(obj.listed, "gas station", marks, solid, deco)
            for prefix, mesh, vertex in (("1WALL", solid, of_solid), ("nocol", deco, of_deco)):
                if mesh is not None:
                    obj.add(f"{prefix}_fuel_{tx}_{ty}", "props", *mesh, owners=vertex[mesh[2][:, 0]])
                    tris["fuel"] = tris.get("fuel", 0) + len(mesh[2])
        except Exception as e:
            log(f"Gas stations, tile {tx},{ty}: {type(e).__name__}: {e}")
    def on_ground(x, y):
        la, lo, _ = frame.enu_to_geodetic(np.asarray(x, float), np.asarray(y, float), 0.0)
        z = np.array([elev(float(a), float(b)) for a, b in zip(np.atleast_1d(la), np.atleast_1d(lo))])
        return frame.geodetic_to_enu(la, lo, z)[2]

    @functools.cache
    def terrain_faces():
        return parking_points[np.concatenate(list(ggroups.values()))] if ggroups else np.empty((0, 3, 3))

    if lifts:
        groups, textures = cableways.tile(lifts, box, on_ground, anc.get("rules", {}).get("country"), obj.listed)
        tris.update(_write_owned_props(obj, f"{tx}_{ty}", groups))
        printed.update(textures)
    if roadside:
        surface = buildscenery.parking_ground(parking_points, ggroups, on_ground)
        paved = parking_points[ggroups.get("1ROAD", np.empty((0, 3), np.int64))][:, :, :2]
        road = [paved, *(volume[0][:, :, :2] for volume in volumes)]
        road.extend(seating.road_triangles(segments, widths) for segments, widths in road_footprints)
        counts, artwork = _write_roadside_props(obj, f"{tx}_{ty}", roadside, surface, road, rings, wet,
                                               road_footprints, anc.get("rules", {}).get("country"))
        printed.update(artwork)
        tris.update(counts)
    try:                        # pools, playgrounds, graves, silos, tanks, masts (leisure.py), standing on our ground
        marks = {}
        floors = [v[0] for v, *_ in nearby if len(v[0])]
        for prefix, mesh in leisure.build(frame, blockworker._s.md, tx, ty, on_ground, rings, marks,
                                          road_footprints=road_footprints, road_floors=floors,
                                          terrain_faces=terrain_faces).items():
            vertex = _marked(obj.listed, LEISURE_KINDS[prefix], mesh, marks.get(prefix, []))
            obj.add(f"{prefix}_{tx}_{ty}", leisure.MATERIAL, *mesh, owners=vertex[mesh[2][:, 0]])
            tris["leisure"] = tris.get("leisure", 0) + len(mesh[2])
    except Exception as e:
        log(f"Leisure grounds, tile {tx},{ty}: {type(e).__name__}: {e}")
    if data.get("park") and anc.get("parked_cars", True):
        try:
            placed = []
            surface = buildscenery.parking_ground(parking_points, ggroups, on_ground)
            mesh = buildscenery.car_mesh(data["park"], surface, rings, rclasses, placed)
            if mesh is not None:
                obj.listed.parked.extend(placed)
                obj.add(f"1WALL_carcol_{tx}_{ty}", "asphalt", *mesh)
                tris["cars"] = tris.get("cars", 0) + len(mesh[2])
        except Exception as e:
            log(f"Parked cars, tile {tx},{ty}: {type(e).__name__}: {e}")
    try:
        items = parallel.retry_locked(lambda: trees.tile_items(frame, tx, ty, veg, elev))
    except Exception as e:      # (missing tree data shouldn't stop the track)
        log(f"Trees, tile {tx},{ty}: {type(e).__name__}: {e}")
        items = []
    extra = [("deciduous", x, y, z, yaw, h, rank) for x, y, z, yaw, h, rank in street_trees]
    items = trees.clear_of_parking(trees.clear_of_buildings(items, rings), plant_spots)
    extra = trees.clear_of_parking(trees.clear_of_buildings(extra, rings), plant_spots)
    paved_faces = parking_points[ggroups.get("1ROAD", np.empty((0, 3), np.int64))]
    before = len(items) + len(extra)
    items = trees.clear_of_paved_ground(items, paved_faces)
    extra = trees.clear_of_paved_ground(extra, paved_faces)
    blocked_on_road = before - len(items) - len(extra)
    zone = trees.tile_zone(frame, items + extra)
    country = anc.get("rules", {}).get("country")
    to_treefx(obj.listed, items + extra, wet, zone, country)      # (rocks stay in items: rocks.meshes)
    try:                        # cheap bushes in groups on shrubland (bushes.py)
        cheap = trees.clear_of_parking(
            trees.clear_of_buildings(bushes.tile_items(frame, blockworker._s, tx, ty, grid, items + extra, zone), rings),
            plant_spots)
        count = len(cheap)
        cheap = trees.clear_of_paved_ground(cheap, paved_faces)
        blocked_on_road += count - len(cheap)
        to_treefx(obj.listed, cheap, wet, zone, country)
    except Exception as e:      # (rather without them than without the tile)
        log(f"Cheap bushes, tile {tx},{ty}: {type(e).__name__}: {e}")
    if blocked_on_road:
        log(f"Paved ground: {blocked_on_road} plants rejected in tile {tx},{ty}")
    places = {}
    for prefix, mesh in rocks.meshes(items, wet, places).items():     # boulders (rocks.py)
        numbers = [obj.listed.new("rock", x, y, z) for x, y, z in places[prefix]]
        obj.add(f"{prefix}_rocks_{tx}_{ty}", rocks.MATERIAL, *mesh, owners=np.repeat(numbers, len(mesh[2]) // len(numbers)))
        tris["rocks"] = tris.get("rocks", 0) + len(mesh[2])
    obj.close()
    obj.editor.data["build"] = {key: data[key] for key in ("editor", "props", "guardrails", "park", "fuel", "footprints", "footprint_cls") if key in data}
    if obj.source_ownership:
        obj.editor.data["build"]["source_ownership"] = obj.source_ownership
    obj.editor.finish(meshes=obj.mesh_facts)
    msgs += obj.problems
    return obj.objects, obj.nv, tris, unknown, msgs, printed, wall_panels


if __name__ == "__main__":
    main()
