"""The fine, carved mesh of the Alpine cliff faces (songalpinecliffs)."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"src"))
from track import songalpinecliffs  # noqa: E402


def wall(rows=9, cols=13, pitch=5., rise=20.):
    """A grid wall: cols points along x, each row pitch metres further along z and rise metres higher."""
    X, Z = np.meshgrid(np.arange(cols)*pitch, np.arange(rows)*pitch)
    points = np.stack((X, Z/pitch*rise, Z), axis=-1).reshape(-1, 3)
    base = np.arange(rows*cols).reshape(rows, cols)[:-1, :-1]
    t = (base[..., None, None]+np.array([[0, cols, 1], [1, cols, cols+1]])).reshape(-1, 3)
    return points, t


def edges(t):
    """Each undirected edge of the triangles t and how many of them share it."""
    return np.unique(np.sort(t[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1), axis=0, return_counts=True)


class CliffMeshTest(unittest.TestCase):
    def test_long_edges_split_without_a_gap(self):
        points, t = wall()
        border = edges(t)[0][edges(t)[1] == 1]
        mesh = songalpinecliffs.split(points, t, np.full(len(points), 4.))
        share, parent, fine = mesh["share"], mesh["parent"], mesh["triangles"]
        position = np.einsum("nk,nkd->nd", mesh["point_share"], points[t[mesh["point_parent"]]])
        where, count = edges(fine)
        # Watertight: inside, every edge has two triangles; the border kept its edges, which the meadow shares.
        self.assertEqual(set(map(tuple, where[count == 1])), set(map(tuple, border)))
        self.assertLessEqual(count.max(), 2)
        length = np.linalg.norm(position[where[:, 0]]-position[where[:, 1]], axis=1)
        self.assertLess(length[count == 2].max(), 21.)                      # one end may belong to a kept border edge
        self.assertLess(np.median(length[count == 2]), 4.)
        # Each corner lies where its share of the parent triangle says, for the parent's texture coordinates.
        corner = np.einsum("nck,nkd->ncd", share, points[t[parent]])
        np.testing.assert_allclose(corner, position[fine], atol=1e-6)
        before, after = (np.cross(p[q[:, 1]]-p[q[:, 0]], p[q[:, 2]]-p[q[:, 0]]) for p, q in ((points, t), (position, fine)))
        np.testing.assert_allclose(after.sum(axis=0), before.sum(axis=0))
        self.assertGreater((after@before[0]).min(), 0.)

    def test_far_cliffs_stay_coarse(self):
        points, t = wall()
        self.assertEqual(len(songalpinecliffs.split(points, t, np.full(len(points), 60.))["triangles"]), len(t))

    def test_rock_stands_out_of_the_wall_in_ledges_and_ribs(self):
        rng = np.random.default_rng(3)
        p = np.column_stack((rng.uniform(0., 400., 20000), rng.uniform(0., 160., 20000), np.zeros(20000)))
        out = songalpinecliffs.rock(p, "pass")
        self.assertGreater(out.std(), .7)
        self.assertLess(np.abs(out).max(), 8.)
        # The same place gives the same rock, whichever mesh asks: that keeps neighbouring tiles closed.
        np.testing.assert_allclose(songalpinecliffs.rock(p[:50], "pass"), out[:50])
        # Beds run on along the wall, joints run up it: neither is plain noise.
        step = np.abs(songalpinecliffs.rock(p+[0., 6., 0.], "pass")-out).mean()
        self.assertGreater(step, .4)

    def test_the_border_keeps_its_place(self):
        points, t = wall()
        depth = np.zeros(len(points))
        inner = (points[:, 0] > 10.) & (points[:, 0] < 50.) & (points[:, 2] > 8.) & (points[:, 2] < 32.)
        depth[inner] = 1.
        mesh = songalpinecliffs.carve(points, t, np.tile([0., .24, -.97], (len(points), 1)), depth,
                                      np.full(len(points), 100.), "pass")
        kept = np.unique(edges(t)[0][edges(t)[1] == 1])
        np.testing.assert_allclose(mesh["points"][kept], points[kept])
        moved = np.linalg.norm(mesh["points"]-mesh["flat"], axis=1)
        self.assertGreater(moved.max(), 1.)
        np.testing.assert_allclose(mesh["points"][:, 1], mesh["flat"][:, 1])      # out of the wall, never up or down
        np.testing.assert_allclose(np.linalg.norm(mesh["normal"], axis=1), 1., atol=1e-6)


if __name__ == "__main__":
    unittest.main()
