"""A Kunos layout's KN5 files merged into one KN5 with every mesh in the world's frame, as the Editor reads ours."""
import os
import sys
import tempfile
import unittest

import numpy as np

ENGINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(ENGINE, "..", "src")))

from track import kn5, kunosmerge  # noqa: E402

IDENTITY = (1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0)


def translate(x, y, z):
    """A KN5 row-vector matrix moving by (x, y, z), as a 4×4 array. Pure."""
    m = np.eye(4)
    m[3, :3] = x, y, z
    return m


def dummy(name, matrix, children=()):
    return kn5.Node(1, name, 1, matrix=tuple(float(v) for v in np.asarray(matrix).ravel()), children=list(children))


def mesh(name, points, material=0):
    v = np.zeros(len(points), kn5.VERTEX)
    v["pos"] = points
    v["normal"] = (0, 1, 0)
    return kn5.Node(2, name, 1, vertices=v, indices=np.arange(len(points), dtype="<u2"), material=material,
                    lod_out=100.0, bs_center=(0.0, 0.0, 0.0), bs_radius=1.0)


def material(name, texture):
    return kn5.Material(name, "ksPerPixel", 0, 0, 0, [("ksDiffuse", 0.4, (0, 0), (0, 0, 0), (0, 0, 0, 0))],
                        [("txDiffuse", 0, texture)])


def find(node, name):
    if node.name == name:
        return node
    for c in node.children:
        if (hit := find(c, name)):
            return hit
    return None


TRIANGLE = [(1, 2, 3), (2, 2, 3), (1, 2, 4)]


class KunosMergeTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.dir.name, "out.kn5")

    def tearDown(self):
        self.dir.cleanup()

    def file(self, name, root, textures=(("grass.dds", b"A" * 16),), materials=None):
        path = os.path.join(self.dir.name, name)
        kn5.write(path, list(textures), materials or [material("grass", "grass.dds")], root)
        return path

    def test_bakes_nested_frames_into_world_vertices(self):
        a = self.file("a.kn5", dummy("root", IDENTITY, [dummy("fbx", translate(10, 0, 0), [mesh("wall_a", TRIANGLE)])]))
        boxes = kunosmerge.merge([(a, translate(0, 0, 5))], self.out)
        self.assertEqual([m["name"] for m in kn5.scan(self.out)["meshes"]], ["wall_a"])
        node = find(kn5.read(self.out)["root"], "wall_a")
        np.testing.assert_allclose(node.vertices["pos"][0], [11, 2, 8], atol=1e-5)
        np.testing.assert_allclose(boxes[0]["lo"], [11, 2, 8], atol=1e-5)
        np.testing.assert_allclose(boxes[0]["hi"], [12, 2, 9], atol=1e-5)
        self.assertFalse(boxes[0]["ac"])

    def test_turns_normals_with_the_frame(self):
        quarter = np.array([[0, 0, -1, 0], [0, 1, 0, 0], [1, 0, 0, 0], [0, 0, 0, 1.]])     # x → -z, z → x
        m = mesh("side", TRIANGLE)
        m.vertices["normal"] = (1, 0, 0)
        a = self.file("a.kn5", dummy("root", IDENTITY, [dummy("turned", quarter, [m])]))
        kunosmerge.merge([(a, None)], self.out)
        node = find(kn5.read(self.out)["root"], "side")
        np.testing.assert_allclose(node.vertices["normal"][0], [0, 0, -1], atol=1e-6)
        np.testing.assert_allclose(node.vertices["pos"][0], [3, 2, -1], atol=1e-5)

    def test_keeps_ac_subtrees_with_their_world_matrix(self):
        cone = mesh("cone", TRIANGLE)
        a = self.file("a.kn5", dummy("root", IDENTITY, [dummy("fbx", translate(10, 0, 0), [
            dummy("AC_POBJECT_1", translate(3, 0, 0), [cone])])]))
        boxes = kunosmerge.merge([(a, None)], self.out)
        node = find(kn5.read(self.out)["root"], "AC_POBJECT_1")
        self.assertEqual(node.matrix[12:15], (13.0, 0.0, 0.0))
        self.assertEqual([c.name for c in node.children], ["cone"])
        np.testing.assert_allclose(node.children[0].vertices["pos"][0], [1, 2, 3])     # (its own frame, unchanged)
        self.assertTrue(boxes[0]["ac"])
        np.testing.assert_allclose(boxes[0]["lo"], [14, 2, 3], atol=1e-5)

    def test_points_keep_their_world_matrix(self):
        a = self.file("a.kn5", dummy("root", IDENTITY, [dummy("fbx", translate(10, 0, 0), [
            dummy("AC_START_0", translate(0, 1, 0)), mesh("road", TRIANGLE)])]))
        kunosmerge.merge([(a, None)], self.out)
        self.assertEqual(tuple(kn5.scan(self.out)["points"]["AC_START_0"][12:15]), (10.0, 1.0, 0.0))

    def test_clashing_texture_names_are_renamed(self):
        a = self.file("a.kn5", dummy("root", IDENTITY, [mesh("ga", TRIANGLE)]),
                      textures=[("grass.dds", b"A" * 16), ("sky.dds", b"S" * 8)])
        b = self.file("b.kn5", dummy("root", IDENTITY, [mesh("gb", TRIANGLE, material=1)]),
                      textures=[("grass.dds", b"B" * 16), ("sky.dds", b"S" * 8)],
                      materials=[material("sky", "sky.dds"), material("grass", "grass.dds")])
        kunosmerge.merge([(a, None), (b, None)], self.out)
        k = kn5.read(self.out)
        textures = {name: data for name, _active, data in k["textures"]}
        self.assertEqual(sorted(textures), ["grass.dds", "grass~1.dds", "sky.dds"])
        self.assertEqual(textures["grass~1.dds"], b"B" * 16)
        gb = find(k["root"], "gb")
        self.assertEqual(gb.material, 2)
        self.assertEqual(k["materials"][gb.material].maps[0][2], "grass~1.dds")
        self.assertEqual(find(k["root"], "ga").material, 0)

    def test_the_written_file_reads_to_its_end(self):
        a = self.file("a.kn5", dummy("root", IDENTITY, [mesh("x", TRIANGLE), dummy("AC_PIT_0", translate(1, 0, 0))]))
        b = self.file("b.kn5", dummy("root", IDENTITY, [mesh("y", TRIANGLE)]))
        boxes = kunosmerge.merge([(a, None), (b, translate(0, 5, 0))], self.out)
        k = kn5.read(self.out)
        self.assertEqual(k["end"], os.path.getsize(self.out))
        self.assertEqual([b["name"] for b in boxes], [m["name"] for m in kn5.scan(self.out)["meshes"]])


    def test_a_save_copies_ac_subtrees_unchanged_and_filters_the_meshes_after_them(self):
        a = self.file("a.kn5", dummy("root", IDENTITY, [mesh("fence", TRIANGLE), dummy("AC_POBJECT_1", translate(3, 0, 0), [
            mesh("cone", TRIANGLE), dummy("AC_POBJECT_1_LOD", IDENTITY, [mesh("cone_lod", TRIANGLE)])]), mesh("house", TRIANGLE)]))
        kunosmerge.merge([(a, None)], self.out)
        saved = os.path.join(self.dir.name, "saved.kn5")
        numbers = kn5.without_faces(self.out, saved, {3: np.ones(1, bool)})       # (house: the fourth mesh, after the cones)
        self.assertEqual(numbers, {0: 0, 1: 1, 2: 2, 3: None})
        k = kn5.read(saved)
        self.assertEqual(k["end"], os.path.getsize(saved))
        self.assertEqual([m.name for m in kn5.walk_meshes(k["root"])], ["fence", "cone", "cone_lod"])
        self.assertEqual(find(k["root"], "AC_POBJECT_1").matrix[12:15], (3.0, 0.0, 0.0))

    def test_a_save_refuses_to_change_a_mesh_inside_a_subtree(self):
        a = self.file("a.kn5", dummy("root", IDENTITY, [dummy("AC_POBJECT_1", translate(3, 0, 0), [mesh("cone", TRIANGLE)])]))
        kunosmerge.merge([(a, None)], self.out)
        with self.assertRaisesRegex(ValueError, "AC_POBJECT_1"):
            kn5.without_faces(self.out, os.path.join(self.dir.name, "saved.kn5"), {0: np.ones(1, bool)})


if __name__ == "__main__":
    unittest.main()
