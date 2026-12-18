"""The Editor's objects of an imported Kunos layout: the visible meshes standing in one place (a grandstand's parts and their LODs)
are one object; the ground's meshes are ground; a wall goes with the one object it runs along, else it is an object of its own."""
import os
import sys
import unittest

import numpy as np

ENGINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(ENGINE, "..", "src")))

from track import kunosobjects, objectlist  # noqa: E402

KEYS = ("ROAD", "KERB", "GRASS", "SAND", "GRAVEL")
MATERIALS = [f"mat{i}" for i in range(8)]


def mesh(name, triangles=1, material=0, renderable=1):
    return {"name": name, "indices": 3 * triangles, "material": material, "renderable": renderable}


def box(name, lo, hi, ac=False):
    return {"name": name, "lo": list(lo), "hi": list(hi), "ac": ac}


NONE = (np.zeros((0, 3)), np.zeros((0, 3), int))


def objects(pairs):
    meshes, boxes = zip(*pairs)
    return kunosobjects.objects_of(list(meshes), list(boxes), MATERIALS, KEYS, lambda i: NONE)[0]["kunos"]


def line(a, b, height, base=0.0):
    """Vertices every metre along a vertical strip from a to b (x, z), from base to height. Pure."""
    n = int(np.hypot(b[0] - a[0], b[1] - a[1])) + 1
    x, z = np.linspace(a[0], b[0], n), np.linspace(a[1], b[1], n)
    return np.concatenate([np.stack([x, np.full(n, base), z], 1), np.stack([x, np.full(n, height), z], 1)])


def strip(a, b, height, base=0.0):
    """line's vertical strip with its triangles: (points, triangles). Pure."""
    points = line(a, b, height, base)
    n = len(points) // 2
    j = np.arange(n - 1)
    return points, np.concatenate([np.stack([j, j + 1, n + j], 1), np.stack([j + 1, n + j + 1, n + j], 1)])


def grid(lo, hi, step):
    """Flat ground vertices every step metres over [lo, hi]². Pure."""
    a = np.arange(lo, hi + step, step)
    x, z = np.meshgrid(a, a)
    return np.stack([x.ravel(), np.zeros(x.size), z.ravel()], 1)


def sheet(x0, x1, z0, z1, step, height=lambda x, z: 0 * x):
    """A ground-like sheet over [x0, x1] × [z0, z1] with a vertex every step metres at height(x, z): (points, triangles). Pure."""
    xs, zs = np.arange(x0, x1 + step / 2, step), np.arange(z0, z1 + step / 2, step)
    x, z = np.meshgrid(xs, zs)
    points = np.stack([x.ravel(), height(x, z).ravel(), z.ravel()], 1)
    w = len(xs)
    r, c = np.meshgrid(np.arange(len(zs) - 1), np.arange(w - 1), indexing="ij")
    a = (r * w + c).ravel()
    return points, np.concatenate([np.stack([a, a + w, a + 1], 1), np.stack([a + 1, a + w, a + w + 1], 1)])


def joined(*parts):
    """Several (points, triangles) as one mesh's. Pure."""
    points, triangles, at = [], [], 0
    for p, t in parts:
        points.append(p)
        triangles.append(t + at)
        at += len(p)
    return np.concatenate(points), np.concatenate(triangles)


def box_of(name, points):
    return box(name, points.min(0), points.max(0))


TREES = ["ksTree"] * len(MATERIALS)


def listed(meshes, boxes, keys, geometry, shaders=()):
    """objects_of's (objects, orders) for meshes with their geometry [(points, triangles)], shaders by material. Pure."""
    return kunosobjects.objects_of(meshes, boxes, MATERIALS, keys, geometry.__getitem__, shaders)


def meshes_of(named):
    """(meshes, boxes, geometry) of [(name, (points, triangles)) or (name, geometry, renderable)], each its material in order.
    Pure."""
    meshes = [mesh(n[0], max(1, len(n[1][1])), material=i % len(MATERIALS), renderable=n[2] if len(n) > 2 else 1)
              for i, n in enumerate(named)]
    geometry = [n[1] for n in named]
    return meshes, [box_of(n[0], g[0]) for n, g in zip(named, geometry)], geometry


def entry_of(named, keys=KEYS, shaders=()):
    """The entry of meshes [(name, (points, triangles)) or (name, geometry, renderable)]. Pure."""
    meshes, boxes, geometry = meshes_of(named)
    return listed(meshes, boxes, keys, geometry, shaders)[0]["kunos"]


def layer(x, z, width, height):
    """A flat square of branches, width across, centred on (x, z) at height. Pure."""
    h = width / 2
    points = np.array([(x - h, height, z - h), (x + h, height, z - h), (x + h, height, z + h), (x - h, height, z + h)], float)
    return points, np.array([[0, 1, 2], [0, 2, 3]])


def pine(x):
    """A pine as Kunos makes them (Barcelona's AL): a tall trunk card and branch layers 6 m across around it, each its own
    vertices, their centres off the trunk. Pure."""
    return joined(strip((x - 0.5, 0), (x + 0.5, 0), 10.0), layer(x + 0.8, 0.3, 6, 3), layer(x - 1.2, -0.5, 7, 5),
                  layer(x + 0.4, 1.1, 5, 7))


def tree(x, z=0.0, height=6.0, cards=2):
    """A billboard tree as Kunos makes them: cards crossed at (x, z), each its own vertices. Pure."""
    return joined(*(strip((x - 1.5 * np.cos(a), z - 1.5 * np.sin(a)), (x + 1.5 * np.cos(a), z + 1.5 * np.sin(a)), height)
                    for a in np.linspace(0, np.pi, cards, endpoint=False)))


def interleaved(*parts):
    """parts as one mesh whose triangles take turns between them, as Kunos merges a forest. Pure."""
    points, triangles = joined(*parts)
    owner = np.concatenate([np.full(len(t), k) for k, (_, t) in enumerate(parts)])
    turn = np.argsort(np.concatenate([np.arange((owner == k).sum()) for k in range(len(parts))]), kind="stable")
    return points, triangles[turn], owner[turn]


def walls_beside(fence, wall):
    """The entry of a visible mesh "fence" and a wall "05WALL010", each with its vertices. Pure."""
    meshes, points = [mesh("fence"), mesh("05WALL010", renderable=0)], {0: fence, 1: wall}
    boxes = [box_of(m["name"], points[i]) for i, m in enumerate(meshes)]
    return kunosobjects.objects_of(meshes, boxes, MATERIALS, KEYS, lambda i: (points[i], NONE[1]))[0]["kunos"]


def object_of(e, name):
    """The number of the object whose meshes include the one called name. Pure."""
    return next(k for k, d in enumerate(e["details"]) if name in d["meshes"])


def grandstand(x=0.0, step=1.0):
    """A grandstand's three parts as Kunos models them: steps rising 10 m over 20 m, seats on them, and the frame under
    them. Pure."""
    rise = lambda x, z: 0.5 * z
    base = sheet(x, x + 50, 0, 20, step, rise)
    seats = sheet(x, x + 50, 0, 20, 2 * step, lambda x, z: rise(x, z) + 0.5)
    frame = joined(*(strip((x, z), (x + 50, z), 0.5 * z) for z in (2, 6, 10, 14, 18)))
    return base, seats, frame


class KunosObjectsTest(unittest.TestCase):
    def test_a_visible_mesh_is_one_object(self):
        out, orders = kunosobjects.objects_of([mesh("bushes_small031", 100, material=4)],
                                              [box("bushes_small031", (0, 0, 0), (4, 2, 6))], MATERIALS, KEYS, lambda i: NONE)
        e = out["kunos"]
        self.assertEqual(orders, {})
        self.assertEqual((e["kinds"], e["sorts"], e["faces"], e["parents"]), (["kunos"], ["mat4"], [[[0, 0, 100]]], [-1]))
        self.assertEqual(e["at"], [[2.0, 1.0, 3.0]])
        self.assertEqual(e["details"], [{"mesh": "bushes_small031", "meshes": ["bushes_small031"]}])
        self.assertTrue(objectlist.well_formed(out))

    def test_the_parts_of_a_grandstand_and_their_lods_are_one_object(self):
        # (Barcelona, ks_barcelona.kn5: GSTAND_{BASE,STRUC,ALPHA}_LOD{A,B,C}_004, nine meshes side by side under the FBX root)
        base, seats, frame = grandstand()
        coarse = grandstand(step=5.0)[0]
        e = entry_of([("GSTAND_BASE_LODA_004", base), ("GSTAND_ALPHA_LODA_004", seats), ("GSTAND_STRUC_LODA_004", frame),
                      ("GSTAND_BASE_LODB_004", coarse)])
        self.assertEqual(e["kinds"], ["kunos"])
        self.assertEqual(e["faces"], [[[0, 0, len(base[1])], [1, 0, len(seats[1])], [2, 0, len(frame[1])],
                                       [3, 0, len(coarse[1])]]])
        self.assertEqual(e["details"][0]["meshes"], ["GSTAND_BASE_LODA_004", "GSTAND_ALPHA_LODA_004", "GSTAND_STRUC_LODA_004",
                                                     "GSTAND_BASE_LODB_004"])
        self.assertEqual(e["at"], [[25.0, 5.25, 10.0]])
        self.assertTrue(objectlist.well_formed({"kunos": e}))

    def test_lods_numbered_apart_are_one_object(self):
        # (Barcelona: BBGRASS_LOW_8_KSLAYER3 and BBGRASS_MID_17_KSLAYER4 are one bush at two distances)
        near = joined(*(strip((x, 0), (x, 4), 1.2) for x in np.arange(0, 6, 0.5)))
        far = joined(*(strip((x, 0), (x, 4), 1.2) for x in np.arange(0, 5.6, 1.5)))     # (sparser: it falls apart)
        e = entry_of([("BBGRASS_MID_17_KSLAYER4", near), ("BBGRASS_LOW_8_KSLAYER3", far)])
        self.assertEqual(len(e["kinds"]), 1)
        self.assertEqual(e["details"][0]["meshes"], ["BBGRASS_MID_17_KSLAYER4", "BBGRASS_LOW_8_KSLAYER3"])

    def test_trees_merged_into_one_mesh_are_objects_of_their_own(self):
        # (Barcelona: the forest mesh E holds 570 billboard trees, their triangles taking turns)
        points, triangles, owner = interleaved(tree(0), tree(10), tree(20))
        meshes, boxes, geometry = meshes_of([("E", (points, triangles))])
        objects, orders = listed(meshes, boxes, KEYS, geometry)
        e = objects["kunos"]
        self.assertEqual(len(e["kinds"]), 3)
        order = orders[0]
        self.assertEqual(sorted(order.tolist()), list(range(len(triangles))))
        taken = []
        for faces in e["faces"]:
            (number, first, count), = faces
            trees = owner[order[first:first + count]]
            self.assertEqual((number, len(set(trees)), len(trees)), (0, 1, (owner == trees[0]).sum()))
            taken.append(trees[0])
        self.assertEqual(sorted(taken), [0, 1, 2])
        self.assertEqual(sorted(round(at[0]) for at in e["at"]), [0, 10, 20])
        self.assertTrue(objectlist.well_formed(objects))

    def test_a_mesh_of_a_detail_layer_stays_whole(self):
        # (Black Cat County: Bush_LOW_33_KSLAYER1 scatters 874 grass tufts, which AC leaves out at low World Detail)
        points, triangles, _ = interleaved(tree(0), tree(10), tree(20))
        meshes, boxes, geometry = meshes_of([("Bush_LOW_33_KSLAYER1", (points, triangles))])
        meshes[0]["layer"] = 1
        objects, orders = listed(meshes, boxes, KEYS, geometry)
        self.assertEqual((len(objects["kunos"]["kinds"]), orders), (1, {}))

    def test_the_cards_of_one_crown_are_one_tree(self):
        self.assertEqual(len(entry_of([("scottPine_RT2", tree(0, cards=4))])["kinds"]), 1)

    def test_each_tree_goes_with_its_own_far_lod(self):
        # (Barcelona: T3d2 near and T3dlodb2 far; a forest's LOD mesh holds the same trees again)
        near = interleaved(tree(0, cards=4), tree(10, cards=4))[:2]
        far = interleaved(tree(0), tree(10))[:2]
        e = entry_of([("T3d2", near), ("T3dlodb2", far)])
        self.assertEqual(len(e["kinds"]), 2)
        self.assertEqual([sorted(f[0] for f in faces) for faces in e["faces"]], [[0, 1], [0, 1]])
        self.assertEqual(sorted(round(at[0]) for at in e["at"]), [0, 10])

    def test_a_pines_branch_layers_go_with_its_trunk(self):
        # (seen from above the two pines' branches overlap: by the faces alone they would be one thing)
        points, triangles, owner = interleaved(pine(0), pine(5))
        e = entry_of([("AL", (points, triangles))], shaders=TREES)
        self.assertEqual(len(e["kinds"]), 2)
        self.assertEqual(sorted(round(at[0]) for at in e["at"]), [0, 5])
        self.assertEqual(sorted(f[0][2] for f in e["faces"]), [8, 8])

    def test_trees_whose_crowns_touch_stay_apart(self):
        points, triangles, _ = interleaved(tree(0), tree(2.5), tree(5))
        self.assertEqual(len(entry_of([("E", (points, triangles))], shaders=TREES)["kinds"]), 3)

    def test_touching_parts_of_no_tree_are_one_thing(self):
        # (Kunos gives each face of a post its own vertices: the faces touching are one post)
        points, triangles, _ = interleaved(tree(0), tree(2.5), tree(5))
        self.assertEqual(len(entry_of([("pole_track", (points, triangles))])["kinds"]), 1)

    def test_a_pole_beside_a_grandstand_is_an_object_of_its_own(self):
        e = entry_of([("GSTAND_BASE_LODA_", grandstand()[0]), ("Pole_HI_01", strip((52, 10), (52.3, 10), 15))])
        self.assertEqual(len(e["kinds"]), 2)

    def test_a_bush_strip_along_a_fence_is_an_object_of_its_own(self):
        # (Barcelona: fence_track001 and BBGR_EXT_LOW_18_KSLAYER4 run 3 m apart, their bounds almost the same)
        e = entry_of([("fence_track001", strip((0, 0), (100, 100), 2)), ("BBGR_EXT_LOW_18", strip((2.1, -2.1), (102.1, 97.9), 2))])
        self.assertEqual(len(e["kinds"]), 2)

    def test_a_surface_on_the_physics_is_ground(self):
        # (the physics' triangles 10 m across, as Kunos makes them: the visible grass lies on them between their corners too)
        e = entry_of([("1GRASS_physics", sheet(0, 50, 0, 50, 10), 0), ("grass_graph004", sheet(0, 50, 0, 50, 1, lambda x, z: 0.05 + 0 * x))])
        self.assertEqual((e["kinds"], e["sorts"], e["parents"]), (["kunos_ground"], ["mat1"], [-1]))
        self.assertTrue(objectlist.well_formed({"kunos": e}))

    def test_a_verge_reaching_past_the_physics_is_ground(self):
        # (Laguna Seca: track_hi_7_SUB2's gravel and track_low_009_SUB2's dirt lie on the physics at 0.77, the rest past its edge)
        e = entry_of([("01GRAVEL001", sheet(0, 35, 0, 50, 10), 0), ("track_hi_7_SUB2", sheet(0, 50, 0, 50, 1))])
        self.assertEqual(e["kinds"], ["kunos_ground"])

    def test_surface_keys_of_acs_own_list_count_too(self):
        # (Barcelona's surfaces.ini lists PITS, KERB, CURB, ...: its 14GRASS7 is a key of AC's system/data/surfaces.ini)
        e = entry_of([("14GRASS7", sheet(0, 50, 0, 50, 10), 0), ("grass", sheet(0, 50, 0, 50, 1))], keys=("PITS",) + kunosobjects.AC_KEYS)
        self.assertEqual(e["kinds"], ["kunos_ground"])

    def test_grass_tufts_standing_on_the_physics_are_an_object(self):
        tufts = joined(*(strip((x, 0), (x + 0.5, 0.5), 0.6) for x in np.arange(0, 20, 2)))
        e = entry_of([("1GRASS_physics", sheet(0, 50, 0, 50, 10), 0), ("BBGRASS_HI_45_KSLAYER5", tufts)])
        self.assertEqual(e["kinds"], ["kunos"])

    def test_a_grandstand_over_a_hole_in_the_physics_is_no_ground(self):
        # (Barcelona: no physics under GSTAND_BASE_LODA_002, whose steps face up)
        e = entry_of([("1GRASS_physics", sheet(100, 200, 0, 50, 10), 0), ("GSTAND_BASE_LODA_002", grandstand()[0])])
        self.assertEqual(e["kinds"], ["kunos"])

    def test_a_backdrop_beyond_the_physics_is_ground(self):
        # (Barcelona: the satellite terrain Plane001, 1.4 km round the circuit, lies where the physics ends)
        e = entry_of([("1GRASS_physics", sheet(0, 50, 0, 50, 10), 0), ("Plane001", sheet(-700, 700, -700, 700, 50, lambda x, z: -1 + 0 * x))])
        self.assertEqual(e["kinds"], ["kunos_ground"])

    def test_a_wall_goes_with_the_fence_and_its_lod(self):
        fence = strip((0, 0), (20, 0), 1.0)
        meshes = [mesh("fence_HI"), mesh("fence_LOW"), mesh("05WALL010", renderable=0)]
        geometry = [fence, strip((0, 0), (20, 0), 0.9), (line((0, 0.4), (20, 0.4), 3.0), NONE[1])]
        boxes = [box_of(m["name"], g[0]) for m, g in zip(meshes, geometry)]
        e = kunosobjects.objects_of(meshes, boxes, MATERIALS, KEYS, geometry.__getitem__)[0]["kunos"]
        wall = e["kinds"].index("kunos_wall")
        self.assertEqual(e["parents"][wall], object_of(e, "fence_LOW"))
        self.assertEqual(object_of(e, "fence_HI"), object_of(e, "fence_LOW"))

    def test_ac_nodes_surfaces_and_hidden_meshes_are_no_objects(self):
        e = objects([(mesh("cone"), box("cone", (0, 0, 0), (1, 1, 1), ac=True)),
                     (mesh("01ROAD"), box("01ROAD", (0, 0, 0), (9, 0, 9))),
                     (mesh("02KERB003"), box("02KERB003", (0, 0, 0), (1, 0, 9))),
                     (mesh("1GRASS_x"), box("1GRASS_x", (0, 0, 0), (9, 0, 9))),
                     (mesh("shadow", renderable=0), box("shadow", (0, 0, 0), (1, 1, 1))),
                     (mesh("house"), box("house", (0, 0, 0), (5, 5, 5)))])
        self.assertEqual(e["details"], [{"mesh": "house", "meshes": ["house"]}])
        self.assertEqual(e["faces"], [[[5, 0, 1]]])

    def test_a_wall_goes_with_the_fence_it_runs_along(self):
        e = walls_beside(fence=line((0, 0), (20, 0), 1.0), wall=line((0, 0.4), (20, 0.4), 3.0))
        wall = e["kinds"].index("kunos_wall")
        self.assertEqual(e["parents"][wall], object_of(e, "fence"))
        self.assertEqual(e["faces"][wall], [[1, 0, 1]])
        self.assertTrue(objectlist.well_formed({"kunos": e}))

    def test_a_wall_beside_nothing_is_an_object_of_its_own(self):
        e = walls_beside(fence=line((0, 0), (20, 0), 1.0), wall=line((100, 100), (120, 100), 3.0))
        wall = e["kinds"].index("kunos_wall")
        self.assertEqual((e["parents"][wall], e["sorts"][wall]), (-1, "kunos_wall"))

    def test_a_long_wall_on_a_sector_of_grass_is_an_object_of_its_own(self):
        # (Vallelunga: a 150 m wall inside grass_graph004, 635 m across; the grass has vertices all along it)
        e = walls_beside(fence=grid(-300, 300, 0.5), wall=line((0, 0), (150, 0), 3.0))
        self.assertEqual(e["parents"][e["kinds"].index("kunos_wall")], -1)

    def test_a_wall_along_two_fences_goes_with_neither(self):
        meshes = [mesh("fence_a"), mesh("fence_b"), mesh("01WALL7", renderable=0)]
        points = {0: line((0, 0), (10, 0), 1.0), 1: line((10, 0), (20, 0), 1.0), 2: line((0, 0.3), (20, 0.3), 3.0)}
        e = kunosobjects.objects_of(meshes, [box_of(m["name"], points[i]) for i, m in enumerate(meshes)], MATERIALS, KEYS,
                                    lambda i: (points[i], NONE[1]))[0]["kunos"]
        self.assertEqual(e["parents"][e["kinds"].index("kunos_wall")], -1)


if __name__ == "__main__":
    unittest.main()
