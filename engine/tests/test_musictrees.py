"""A song track's trees after a drive: AC bakes shade into their files, which is no change by hand."""
import io
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
from app import musictrack  # noqa: E402
from scenery import treefx  # noqa: E402


def repacked(path, change=lambda name, data: data):
    """Write the tree file at path again in another order, each entry through change."""
    with zipfile.ZipFile(path) as tree:
        files = {n: tree.read(n) for n in tree.namelist()}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as tree:
        for name in sorted(files, reverse=True):
            tree.writestr(name, change(name, files[name]))


def baked(name, data):
    """What CSP does to a mesh when a track loads: a mark in byte 4 and the shade of each vertex."""
    if not name.endswith(".mesh"):
        return data
    data = bytearray(data)
    data[4] = 1
    for vertices in treefx.mesh_vertices(data):
        vertices["rest"][:, treefx.BAKED_SHADE] = 90
    return bytes(data)


class DrivenTreesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.track = Path(folder.name)/"song"
        self.tree = self.track/"extension/trees/alpenrose_shrub.bin"
        self.tree.parent.mkdir(parents=True)
        (self.track/"song.kn5").write_bytes(b"model")
        self.tree.write_bytes(treefx.without_spots(treefx.bin_bytes("alpenrose_shrub")))
        self.made = musictrack._generated(self.track, self.track/"song.kn5")

    def test_the_shade_ac_bakes_is_no_change_by_hand(self):
        before = self.tree.read_bytes()
        repacked(self.tree, baked)
        self.assertNotEqual(self.tree.read_bytes(), before)
        self.assertTrue(musictrack._untouched(self.track, self.made))

    def test_a_tree_changed_by_hand_keeps_its_track(self):
        def taller(name, data):
            return data.replace(b"HEIGHT=", b"HEIGHT=9") if name == "tree.ini" else data

        def moved(name, data):
            data = bytearray(data)
            if name.endswith(".mesh"):
                treefx.mesh_vertices(data)[0]["pos"][0] += .5
            return bytes(data)

        original = self.tree.read_bytes()
        for change in (taller, moved, lambda name, data: data+b"x" if name.endswith(".png") else data):
            self.tree.write_bytes(original)
            repacked(self.tree, change)
            self.assertFalse(musictrack._untouched(self.track, self.made))
        self.tree.write_bytes(b"not a tree")
        self.assertFalse(musictrack._untouched(self.track, self.made))


if __name__ == "__main__":
    unittest.main()
