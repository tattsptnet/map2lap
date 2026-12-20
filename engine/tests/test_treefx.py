"""treefx: our tree looks as CSP tree models (.bin, read the way Content Manager's AcTreeModelConverter writes them) and the
lines of a track's trees.txt."""
import os
import struct
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

import numpy as np

ENGINE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ENGINE)
sys.path.insert(0, os.path.abspath(os.path.join(ENGINE, "..", "src")))

import generator  # noqa: E402
from scenery import treefx, trees  # noqa: E402
from track import make_obj, make_track_folder, objectlist  # noqa: E402


def read_mesh(test, data):
    """A tree .mesh read to its end: texture names, then the count of (diffuse, normal, indices, vertices) parts."""
    o, names, parts = 9, [], 0
    for _ in range(struct.unpack_from("<i", data, 5)[0]):
        n = struct.unpack_from("<i", data, o + 4)[0]
        names.append(data[o + 8:o + 8 + n].decode())
        o += 8 + n
    while o < len(data):
        if struct.unpack_from("<i", data, o)[0] == -1:          # (-1, 4, the trunk's width)
            o += 12
            continue
        ni = struct.unpack_from("<i", data, o + 8)[0]
        nv = struct.unpack_from("<i", data, o + 12 + 2 * ni)[0]
        o += 16 + 2 * ni + 44 * nv
        parts += 1
    test.assertEqual(o, len(data))
    return names, parts


def index_count(data):
    """The count of indices of a tree .mesh's first part. Pure."""
    o = 9
    for _ in range(struct.unpack_from("<i", data, 5)[0]):
        o += 8 + struct.unpack_from("<i", data, o + 4)[0]
    return struct.unpack_from("<i", data, o + 8)[0]


def ini_of(data):
    """{section: {key: value}} of an ini text. Pure."""
    out, section = {}, None
    for line in data.splitlines():
        line = line.strip()
        if line.startswith("["):
            section = out.setdefault(line[1:-1], {})
        elif "=" in line:
            key, value = line.split("=", 1)
            section[key.strip()] = value.strip()
    return out


class MeshTest(unittest.TestCase):
    def test_a_mesh_reads_to_its_end_with_its_names_after_a_four_byte_length(self):
        m = treefx.broadleaf(1, 0, 6, 6.0, 3.0, 3.0, 2.0, 5.0, 0.2)
        data, _ = treefx.mesh_bytes(m, [("a_d.png", b"x"), ("a_n.png", b"y")], 4.0, 10.0)
        self.assertEqual(read_mesh(self, data), (["a_d.png", "a_n.png"], 1))

    def test_a_coarser_lod_keeps_cards_of_the_same_crown(self):
        fine, coarse = (treefx.broadleaf(3, lod, 20, 6.0, 3.0, 3.0, 2.0, 5.0, 0.2) for lod in (0, 1))
        def centres(m, trunk_sides):
            return {tuple(np.round(np.mean(m.p[i:i + 4], axis=0), 4)) for i in range(4 * trunk_sides, len(m.p), 4)}
        self.assertEqual(len(centres(coarse, 5)), 10)
        self.assertLessEqual(centres(coarse, 5), centres(fine, 6))

    def test_every_face_is_written_once(self):
        for name in treefx.MODELS:
            for m in treefx.model(name)[1]:
                self.assertEqual(len({frozenset(t) for t in m.t}), len(m.t), name)


class BinTest(unittest.TestCase):
    def test_generated_trees_keep_the_ground_ratio_brightness_and_only_rounded_crown_smoothing(self):
        self.assertEqual(.8, treefx.BRIGHTNESS)
        expected = {'BRIGHTNESS': treefx.BRIGHTNESS, 'SPECULAR': 1., 'REFLECTIVITY': 1., 'SUBSCATTERING': 0.}
        for name in treefx.MODELS:
            ini = ini_of(treefx.tree_ini(name, *treefx.size(name), ['lod.mesh']))
            shading = ini['SHADING']
            self.assertEqual(float(ini['NORMALS']['SPHERE']), 1. if name in treefx.SMOOTH_CROWNS else 0.)
            # The Alpine trees' loose cards let some light through (test_songalpine).
            for term, value in (expected | ({'SUBSCATTERING': .5} if name in treefx.ALPINE_TREES else {})).items():
                self.assertEqual(float(shading[term]), value, (name, term))

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def test_a_model_holds_its_lods_finest_first_with_their_distances_and_textures(self):
        path = os.path.join(self.dir.name, "birch.bin")
        treefx.write_bin(path, "birch")
        with zipfile.ZipFile(path) as z:
            ini = ini_of(z.read("tree.ini").decode())
            indices = [index_count(z.read(ini[f"LOD_{i}"]["MODEL"])) for i in range(3)]
            self.assertEqual(["600", "700", "800"], [ini[f"LOD_{i}"]["DISTANCE"] for i in range(3)])
            self.assertEqual(sorted(indices, reverse=True), indices)
            self.assertGreater(indices[0], indices[2])
            names, _ = read_mesh(self, z.read(ini['LOD_0']['MODEL']))
            self.assertTrue(all(name in z.namelist() for name in names))
            self.assertEqual(len(names), 2)

    def test_its_size_is_the_one_in_its_tree_ini(self):
        path = os.path.join(self.dir.name, "spruce.bin")
        treefx.write_bin(path, "spruce")
        with zipfile.ZipFile(path) as z:
            basic = ini_of(z.read("tree.ini").decode())["BASIC"]
        self.assertEqual(treefx.size("spruce"), (float(basic["HEIGHT"]), float(basic["WIDTH"])))

    def test_the_same_model_is_the_same_bytes_each_time(self):
        a, b = (os.path.join(self.dir.name, f"{k}.bin") for k in "ab")
        treefx.write_bin(a, "shrub")
        treefx.write_bin(b, "shrub")
        with zipfile.ZipFile(a) as za, zipfile.ZipFile(b) as zb:
            self.assertEqual({n: za.read(n) for n in za.namelist()}, {n: zb.read(n) for n in zb.namelist()})

    def test_write_models_writes_the_named_ones(self):
        self.assertEqual(["birch.bin", "larch.bin"], treefx.write_models(self.dir.name, ["larch", "birch", "larch"]))
        self.assertEqual(["birch.bin", "larch.bin"], sorted(os.listdir(self.dir.name)))


class KindsTest(unittest.TestCase):
    def test_every_sprite_with_a_model_names_one_that_exists(self):
        for sprite in trees.SPRITES:
            model = treefx.model_of(sprite)
            self.assertTrue(model is None or model in treefx.MODELS, sprite)

    def test_regional_kinds_have_their_own_forms_and_unknown_sprites_can_stay_billboards(self):
        for sprite in ("palm", "olive", "stone_pine", "cypress", "acacia", "baobab", "tropical", "juniper", "dry_shrub",
                       "jungle_bush"):
            self.assertEqual(sprite, treefx.model_of(sprite), sprite)
        self.assertIsNone(treefx.model_of("future_species"))
        self.assertEqual("broadleaf", treefx.model_of("linden"))
        self.assertEqual("spruce", treefx.model_of("conifer2"))


class TreesTxtTest(unittest.TestCase):
    def test_a_placement_scales_the_model_to_the_tree_and_its_line_reads_back_the_same(self):
        H, W = treefx.size("broadleaf")
        tree = treefx.placement("broadleaf", (1.5, 700.254, -20.0), 90.4, 2 * H, W / H)
        self.assertEqual({"model": "broadleaf", "pos": [1.5, 700.25, -20.0], "angle": 90.0, "size": 2.0, "width": 1.0}, tree)
        text = treefx.text(tree)
        self.assertTrue(text.startswith("tree: broadleaf.bin;"), text)
        self.assertEqual(tree, treefx.parse(text))

    def test_a_much_narrower_or_wider_tree_keeps_the_model_recognisable(self):
        H, W = treefx.size("spruce")
        self.assertEqual(0.6, treefx.placement("spruce", (0, 0, 0), 0, H, 0.1 * W / H)["width"])
        self.assertEqual(1.6, treefx.placement("spruce", (0, 0, 0), 0, H, 5 * W / H)["width"])

    def test_comments_and_empty_lines_are_no_trees(self):
        self.assertIsNone(treefx.parse("; Map2Lap"))
        self.assertIsNone(treefx.parse(""))


class PlacementsTest(unittest.TestCase):
    """trees.placements: the build's trees (group, x, y, z, rotation, height, random value; ENU) as TreeFX trees of their
    look's model."""

    def test_a_tree_with_a_model_stands_at_its_foot_in_ac_coordinates(self):
        placed = trees.placements([("deciduous", 10.0, 20.0, 5.0, 33.0, 12.0, 0.0)])
        sprite, ratio = trees.look_of(trees.STYLE, "deciduous", "temperate", 5.0, 0.0)
        model = treefx.model_of(sprite)
        self.assertEqual([treefx.placement(model, (10.0, 5.0 - trees.SINK_M, -20.0), 33.0, 12.0, ratio)], placed)

    def test_a_palm_uses_its_own_model(self):
        palm = ("palm", 0.0, 0.0, 1.0, 0.0, 9.0, 0.5)
        placed = trees.placements([palm])
        self.assertEqual("palm", placed[0]["model"])

    def test_a_mediterranean_look_uses_its_olive_model(self):
        olive = next(t for t in (("deciduous", 0.0, 0.0, 1.0, 0.0, 9.0, k / 1000) for k in range(8))
                     if trees.look_of({**trees.STYLE, **trees.ZONE_STYLE["mediterranean"]}, "deciduous", "mediterranean",
                                      1.0, t[6])[0] == "olive")
        placed = trees.placements([olive], zone="mediterranean")
        self.assertEqual("olive", placed[0]["model"])

    def test_a_tree_in_water_is_none_and_a_rock_no_tree(self):
        rock = ("rock", 0.0, 0.0, 1.0, 0.0, 2.0, 0.5)
        wet = ("deciduous", 5.0, 0.0, 1.0, 0.0, 9.0, 0.5)
        self.assertEqual([], trees.placements([rock, wet], wet=lambda x, y: x > 1))

    def test_a_low_tree_is_at_least_as_high_as_a_bush(self):
        placed = trees.placements([("deciduous", 0.0, 0.0, 1.0, 0.0, 0.1, 0.0)])
        self.assertEqual(round(0.8 / treefx.size(placed[0]["model"])[0], 3), placed[0]["size"])


class TileTreesTest(unittest.TestCase):
    """A build's trees and bushes all go to the tile's list as TreeFX trees: none is a billboard any more."""

    def test_the_trees_go_to_the_tile_s_list_rocks_stay_for_their_meshes(self):
        items = [("deciduous", 0.0, 0.0, 1.0, 0.0, 9.0, 0.0), ("palm", 1.0, 0.0, 1.0, 0.0, 9.0, 0.0), ("rock", 2.0, 0.0, 1.0, 0.0, 1.0, 0.0)]
        listed = objectlist.TileList()
        make_obj.to_treefx(listed, items, None, "temperate")
        self.assertEqual(trees.placements(items), listed.treefx)
        self.assertEqual(2, len(listed.treefx))

    def test_every_look_of_every_zone_has_a_model(self):
        looks = {sprite for style in [trees.STYLE, *trees.ZONE_STYLE.values()] for group in style.values() for sprite, _ in group}
        self.assertEqual(set(), {sprite for sprite in looks | set(trees.SPRITES) if treefx.model_of(sprite) is None})

    def test_the_generator_has_no_billboards_left(self):
        import inspect
        self.assertNotIn("treefx", inspect.signature(generator.build).parameters)
        self.assertFalse(hasattr(trees, "billboards"))


class TrackFolderTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = self.dir.name
        os.makedirs(os.path.join(self.root, "extension"))
        self.config = os.path.join(self.root, "extension", "ext_config.ini")
        with open(self.config, "w", encoding="utf-8") as f:
            f.write(make_track_folder.EXT_CONFIG)

    def listed(self, *models):
        return {"next": len(models), "trees": {str(k): treefx.placement(m, (k, 1.0, 2.0), 0, 5.0, 0.5)
                                               for k, m in enumerate(models)}}

    def test_a_track_with_treefx_trees_gets_their_models_their_lines_and_its_config(self):
        make_track_folder.write_trees(self.root, self.listed("birch", "spruce", "birch"))
        folder = os.path.join(self.root, "extension", "trees")
        self.assertEqual(["birch.bin", "spruce.bin", "trees.txt"], sorted(os.listdir(folder)))
        with open(os.path.join(folder, "trees.txt"), encoding="utf-8") as f:
            lines = [t for t in map(treefx.parse, f.read().splitlines()) if t]
        self.assertEqual(list(self.listed("birch", "spruce", "birch")["trees"].values()), lines)
        with open(self.config, encoding="utf-8") as f:
            self.assertIn("\n[TREES]\nLIST_0 = trees/trees.txt\n", f.read())

    def test_a_track_without_keeps_no_trees_of_an_earlier_build(self):
        make_track_folder.write_trees(self.root, self.listed("birch"))
        with open(self.config, "w", encoding="utf-8") as f:     # (make writes it anew)
            f.write(make_track_folder.EXT_CONFIG)
        make_track_folder.write_trees(self.root, None)
        self.assertFalse(os.path.exists(os.path.join(self.root, "extension", "trees")))
        with open(self.config, encoding="utf-8") as f:
            self.assertNotIn("[TREES]", f.read())


if __name__ == "__main__":
    unittest.main()
