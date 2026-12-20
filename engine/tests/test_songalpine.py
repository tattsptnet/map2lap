"""Alpine: the summer pass design's terrain, ground layers and multilayer material."""
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import songpit, songscenery


def mountain_pass(radius, grade):
    """Two 2.4 km straights joined by a half circle, sampled every two metres. Pure."""
    d = np.arange(0., 2401., 2.)
    turn = np.linspace(0., np.pi, round(np.pi*radius/2)+1)[1:-1]
    x = np.r_[0*d, radius*(1-np.cos(turn)), 0*d+2*radius]
    z = np.r_[-d, -d[-1]-radius*np.sin(turn), -d[::-1]]
    heading = np.r_[0*d, turn, 0*d+np.pi]
    edge = 6*np.column_stack((np.cos(heading), 0*x, np.sin(heading)))
    mid = np.column_stack((x, grade*np.arange(len(x))*2, z))
    pit = songpit.PitLane(np.stack((mid-edge, mid, mid+edge), axis=1), False)
    return pit, songscenery.field_edges(mid, edge, pit.width(pit.deck.distance))


def steepness(y, x, z):
    """Slope angle in degrees at each grid vertex. Pure."""
    dz, dx = np.gradient(y, z, x)
    return np.degrees(np.arctan(np.hypot(dx, dz)))


class AlpineTest(unittest.TestCase):
    def test_existing_songs_keep_their_planet(self):
        from track import songmars, songsky
        # Alpine is chosen, never assigned: the auto design keeps hashing over the original six.
        original = ("lava", "alien", "desert", "jungle", "ocean", "ice")
        self.assertIn("alpine", songmars.LANDSCAPES)
        for i in range(300):
            seed = f"song-{i}"
            self.assertEqual(songmars.planet(seed), original[songsky._seed(f"planet/{seed}") % 6])

    def test_alpine_is_a_design_for_both_layouts(self):
        from track import songtrack
        for kind in ("route", "circuit"):
            self.assertEqual(songtrack.resolve_design(kind, "seed", "alpine"), "alpine")

    def test_mountains_rise_beyond_the_pass_and_spare_both_roads(self):
        from track import songmars
        pit, sides = mountain_pass(200., -.10)
        x, z, y, clearance = songmars.terrain(pit.deck, "pass", rims=sides, world="alpine")
        for line in (pit.deck.centre, *sides):
            i, j = np.searchsorted(x, line[:, 0]), np.searchsorted(z, line[:, 2])
            for dx, dz in ((0, 0), (0, -1), (-1, 0), (-1, -1)):
                self.assertTrue(np.all(y[j+dz, i+dx] < line[:, 1]))
        # The far ring stands well above the nearest road: peaks frame the valley and hide the grid's edge.
        far = clearance > 450.
        j, i = np.nonzero(far)
        j, i = j[::7], i[::7]
        centre = pit.deck.centre[::10]
        nearest = np.argmin((x[i, None]-centre[:, 0])**2+(z[j, None]-centre[:, 2])**2, axis=1)
        self.assertGreater(np.median(y[j, i]-centre[nearest, 1]), 120.)
        # Rock faces steeper than 40 degrees stand in the far ring. Beside the road the hillside between the legs
        # stays exactly as every planet has it.
        angle = steepness(y, x, z)
        self.assertGreater((angle > 40.)[far].mean(), .03)
        base = songmars.terrain(pit.deck, "pass", rims=sides)[2]
        np.testing.assert_array_equal(y[clearance <= 50.], base[clearance <= 50.])
        np.testing.assert_array_equal(y, songmars.terrain(pit.deck, "pass", rims=sides, world="alpine")[2])

    def test_ground_layers_follow_slope_and_distance(self):
        from track import songalpine, songmars
        pit, sides = mountain_pass(200., -.10)
        x, z, y, clearance = songmars.terrain(pit.deck, "pass", rims=sides, world="alpine")
        weights = songalpine.layers(x, z, y, clearance, "pass")
        self.assertEqual(weights.shape, (4, len(z), len(x)))
        np.testing.assert_allclose(weights.sum(axis=0), 1., atol=1e-5)
        meadow, rock, scree, forest = weights
        angle = steepness(y, x, z)
        # Limestone on the cliffs, meadow beside the road.
        self.assertGreater(rock[angle > 45.].mean(), .7)
        self.assertGreater(meadow[clearance < 100.].mean(), .6)
        self.assertGreater(forest.max(), .9)
        self.assertGreater(scree.max(), .5)

    def test_terrain_is_photographic_multilayer_ground(self):
        from track import groundmaterial, songmars
        pit, sides = mountain_pass(200., -.10)
        paint, images, nodes = songmars.scenery(pit, *sides, 0, "pass", world="alpine")
        terrain = next(m for m in paint if m.name == "alpine_terrain")
        self.assertEqual(terrain.shader, groundmaterial.NM4)
        maps = dict((slot, name) for slot, _, name in terrain.maps)
        names = dict(images)
        for channel in "RGBA":
            # Each layer is a photo colour map with its own normal map.
            self.assertIn(maps["txDetail"+channel], names)
            self.assertNotEqual(maps["txNormal"+channel], groundmaterial.FLAT_NORMAL)
            self.assertIn(maps["txNormal"+channel], names)
        mask = Image.open(io.BytesIO(names[maps["txMask"]]))
        self.assertEqual(mask.mode, "RGBA")
        self.assertGreaterEqual(min(mask.size), 1024)
        # Daylight, not a self-lit planet: no emissive glow on the ground.
        props = {key: value for key, value, *_ in terrain.props}
        self.assertEqual(props.get("ksEmissive", 0.), 0.)
        emissive = [p for p in terrain.props if p[0] == "ksEmissive"]
        self.assertTrue(all(max(p[2]) == 0. for p in emissive))
        self.assertTrue(any(n.name.startswith("nocol_alpine_terrain") for n in nodes))

    def test_gentle_rock_and_scree_are_as_pale_as_the_cliffs_above(self):
        from track import songalpine, songmars
        pit, sides = mountain_pass(200., -.10)
        paint, images, _ = songmars.scenery(pit, *sides, 0, "pass", world="alpine")
        images = dict(images)

        def mean(name):
            return np.asarray(Image.open(io.BytesIO(images[name])).convert("RGB").resize((64, 64)), float).mean(axis=(0, 1))
        # The border between both meshes follows the grid's triangles: any difference in colour shows as jagged patches.
        for style in songalpine.STYLES:
            for layer in ("alpine_rock.dds", "alpine_scree.dds"):
                self.assertLess(np.abs(mean(layer)-mean(f"alpine_cliff_{style}.dds")).max(), 12., (layer, style))
        # Bare needle floor lies only where the forest is dense enough to stand on it.
        x, z = np.arange(0., 3000., 10.), np.arange(0., 2500., 10.)
        y = np.zeros((len(z), len(x)))
        floor = songalpine.layers(x, z, y, np.full_like(y, 200.), "pass")[3]
        self.assertGreater((floor > .8).sum(), 2*((floor > .15) & (floor < .6)).sum())

    def test_verge_is_drivable_meadow_that_grows_grass(self):
        from track import songalpine, songmars
        pit, sides = mountain_pass(200., -.10)
        paint, images, nodes = songmars.scenery(pit, *sides, 0, "pass", world="alpine")
        names = [m.name for m in paint]
        # A mountain road runs between meadows: the verge up to the barrier line drives as grass and wears the
        # terrain's own material, so no seam shows where the runoff meets the landscape.
        verge = [n for n in nodes if "_verge_" in n.name]
        self.assertEqual(len({n.name.rsplit("_", 1)[0] for n in verge}), 1)
        self.assertTrue(all(n.name.startswith("1GRASS_") for n in verge))
        self.assertTrue(all(names[n.material] == "alpine_terrain" for n in verge))
        self.assertFalse(any(n.name.startswith("1GRAVEL_") for n in nodes))
        self.assertNotIn("alpine_verge", names)
        # CSP's GrassFX grows blades where the mask's meadow layer (red) lies, none on rock or scree.
        config = songalpine.CONFIG
        self.assertIn("USE_MULTILAYER_MASK = 1", config)
        self.assertIn("MATERIALS = alpine_terrain", config)

    def test_road_is_asphalt_with_white_lines_on_the_lane_seams(self):
        from track import songalpine
        colour, normal = songalpine.road(5)
        image = np.asarray(Image.open(io.BytesIO(colour)).convert("RGB"), dtype=float)
        height, width = image.shape[:2]
        self.assertEqual(Image.open(io.BytesIO(normal)).size, (width, height))
        grey = image.mean(axis=2)
        # Grey asphalt, never the dark blue neon deck.
        self.assertLess(abs(image[..., 2].mean()-image[..., 0].mean()), 12.)
        self.assertTrue(60. < np.median(grey) < 150.)
        # White paint on the direction seam, part of its length (a dashed line), and on the other inner seams.
        per_metre = width/20.
        for seam in (8., 12., 4., 16.):
            column = grey[:, int(seam*per_metre)]
            painted = (column > 200.).mean()
            self.assertTrue(.2 < painted < .8, (seam, painted))
        self.assertLess((grey[:, int(6.*per_metre)] > 200.).mean(), .01)

    def test_asphalt_shows_no_repeating_pattern(self):
        from track import songalpine
        colour, _ = songalpine.road(5)
        grey = np.asarray(Image.open(io.BytesIO(colour)).convert("L"), float)
        per_metre = grey.shape[1]//20
        # One lane between its lines, seen from the car: blurred to 12 cm, the size of a pixel some 60 m ahead.
        lane = grey[:, int(4.3*per_metre):int(7.7*per_metre)]
        k = per_metre//8
        lane = lane[:lane.shape[0]//k*k, :lane.shape[1]//k*k].reshape(lane.shape[0]//k, k, -1, k).mean(axis=(1, 3))
        self.assertLess(lane.std(axis=0).mean()/lane.mean(), .035)
        # Nothing comes back after 2 or 4 metres, the sizes of the photo.
        rest = lane-lane.mean(axis=0)
        for metres in (2, 4):
            again = np.roll(rest, metres*per_metre//k, axis=0)
            self.assertLess((rest*again).mean()/rest.var(), .35, metres)

    def test_far_rock_shows_its_mountain_not_the_repeated_photo(self):
        from track import songalpine, songmars
        pit, sides = mountain_pass(200., -.10)
        _, images, _ = songmars.scenery(pit, *sides, 0, "pass", world="alpine")
        images = dict(images)
        for name in ("alpine_rock.dds", "alpine_scree.dds", "alpine_meadow.dds"):
            # A sixteenth of a tile is what stays of a detail photo across the valley: nearly one colour.
            far = np.asarray(Image.open(io.BytesIO(images[name])).convert("L").resize((16, 16), Image.Resampling.BOX), float)
            self.assertLess(far.std()/far.mean(), .05, name)
        # The baked map carries the large forms instead, at about a metre per pixel.
        macro = Image.open(io.BytesIO(images[songalpine.MACRO])).convert("L")
        self.assertGreaterEqual(min(macro.size), 4096)
        far = np.asarray(macro.resize((256, 256), Image.Resampling.BOX), float)
        self.assertGreater(far.std()/far.mean(), .08)

    def test_erosion_furrows_run_down_the_slope_and_branch(self):
        from track import songalpine
        x, z = np.arange(0., 900., 2.5), np.arange(0., 900., 2.5)
        X, Z = np.meshgrid(x, z)
        slope = .7*X                                        # falls towards -x
        cut, crest = songalpine.furrows(x, z, slope, "pass")
        # Lines along the fall: the surface changes far more across the slope than down it.
        across, along = np.abs(np.diff(cut, axis=0)).mean(), np.abs(np.diff(cut, axis=1)).mean()
        self.assertGreater(across, 1.5*along)
        self.assertTrue(2. < np.ptp(cut) < 40.)
        # crest tells ridge (1) from gully (-1) for the colour map; a plain has neither.
        self.assertGreater(np.corrcoef(cut.ravel(), crest.ravel())[0, 1], .7)
        self.assertLess(np.ptp(songalpine.furrows(x, z, 0.*X, "pass")[0]), 1e-6)

    def test_nothing_of_the_neon_deck_glows_in_daylight(self):
        from track import songalpine
        names = ("music_pit_asphalt", "music_pit_paint", "music_rail_graphite", "music_rail_ceramic",
                 "music_grid_magenta", "music_grid_cyan")
        neon = [songscenery._light_material(name, (3., .1, 2.), name+".png", lit=True) for name in names]
        kept = songscenery._light_material("music_box_light", (1., 1., 1.))
        materials, images = songalpine.daylight([*neon, kept])
        self.assertEqual([m.name for m in materials], [*names, "music_box_light"])
        self.assertIs(materials[-1], kept)
        for material in materials[:-1]:
            glow = [c for key, _, _, c, _ in material.props if key == "ksEmissive"]
            self.assertTrue(all(max(c) == 0. for c in glow), material.name)
            texture = material.maps[0][2]
            mean = np.asarray(Image.open(io.BytesIO(images[texture])).convert("RGB"), float).mean(axis=(0, 1))
            # Asphalt, white paint, wood: nothing blue, cyan or magenta.
            self.assertLess(mean[2], mean[0]+6., material.name)
            self.assertLess(abs(mean[1]-mean[0]), 40., material.name)

    def test_pit_lane_asphalt_lies_at_its_true_size(self):
        pit, _ = mountain_pass(60., .02)
        distance = pit.deck.distance
        centre, right, up = pit.deck.frame(distance)
        edge = right*pit.deck.rim[:, None]
        width = pit.width(distance)
        nodes = songscenery._shoulders(centre, edge, 0, False, width, 1, 0, planet=True)
        lane = [n for n in nodes if n.name.startswith("1PIT_music_lane")]
        u = np.concatenate([n.vertices["uv"][:, 0] for n in lane])
        # One repeat per shoulder width, so the photo is never stretched across the whole apron.
        self.assertAlmostEqual(u.max(), width.max()/songscenery.SHOULDER_WIDTH, delta=.05)

    def test_forest_and_scattered_trees_stand_on_the_ground_clear_of_the_road(self):
        from track import songalpine, songmars
        pit, sides = mountain_pass(200., -.10)
        x, z, y, clearance = songmars.terrain(pit.deck, "pass", rims=sides, world="alpine")
        # On the refined ground, as landscape places them: never on the cliffs.
        x, z, y, clearance = songalpine.refine(x, z, y, clearance, "pass")
        weights = songalpine.layers(x, z, y, clearance, "pass")
        trees = songalpine.trees(x, z, y, clearance, weights, "pass")
        self.assertGreater(len(trees), 1000)
        # The design's own photographic conifers from Blender, and the alpenrose.
        self.assertLessEqual({t["model"] for t in trees}, {"alpine_spruce", "alpine_spruceb", "alpine_fir", "alpine_firb",
                                                          "alpine_maple", "alpine_ash", "alpenrose_shrub"})
        pos = np.array([t["pos"] for t in trees])
        i, j = np.searchsorted(x, pos[:, 0]).clip(1, len(x)-1), np.searchsorted(z, pos[:, 2]).clip(1, len(z)-1)
        # No tree in the barrier corridor; feet at or just under the local ground.
        self.assertGreater(clearance[j, i].min(), songalpine.TREE_CLEAR-10.)
        ground = np.minimum.reduce([y[j+dz, i+dx] for dz in (-1, 0) for dx in (-1, 0)])
        top = np.maximum.reduce([y[j+dz, i+dx] for dz in (-1, 0) for dx in (-1, 0)])
        self.assertTrue(np.all((pos[:, 1] <= top) & (pos[:, 1] >= ground-1.)))
        # None stands on bare rock, interpolated at its foot like the ground.
        a = (pos[:, 0]-x[i-1])/(x[i]-x[i-1])
        b = (pos[:, 2]-z[j-1])/(z[j]-z[j-1])
        rock = weights[1]
        at = (rock[j-1, i-1]*(1-a)+rock[j-1, i]*a)*(1-b)+(rock[j, i-1]*(1-a)+rock[j, i]*a)*b
        self.assertLess(at.max(), .6)

    def test_the_scanned_crowns_show_in_full_only_near_the_camera(self):
        import io
        from scenery import treefx
        for name in treefx.ALPINE_TREES:
            with self.subTest(name=name):
                tree = treefx.read_bin(io.BytesIO(treefx.bin_bytes(name)))
                counts = [len(lod["parts"][0]["indices"])//3 for lod in tree["lods"]]
                shown = [lod["distance"] for lod in tree["lods"]]
                # A forest has a hundred thousand trees: past 150 m each has under 4,000 triangles, past 600 m CSP shows
                # its own far image.
                self.assertLessEqual(shown[0], 300. if name in treefx.PASTURE_TREES else 150.)
                self.assertLess(counts[1], 13000 if name in treefx.PASTURE_TREES else 4000)
                self.assertEqual(len(shown), 2)
                self.assertLessEqual(shown[1], 600.)
                self.assertTrue(all(len(lod["parts"][0]["pos"]) < 65536 for lod in tree["lods"]))
                # Every level is the same tree: as high and about as wide.
                size = np.array([np.abs(lod["parts"][0]["pos"]).max(axis=0) for lod in tree["lods"]])
                np.testing.assert_allclose(size[:, 1], size[0, 1], rtol=.06)
                np.testing.assert_allclose(size[:, [0, 2]].max(axis=1), size[0, [0, 2]].max(), rtol=.2)

    def test_every_tree_has_a_trunk_that_shows_at_any_distance(self):
        from scenery import treefx
        for name in treefx.ALPINE_TREES:
            atlas, lods = treefx.model(name)
            alpha = np.asarray(atlas)[..., 3]
            for level, mesh in enumerate(lods):
                with self.subTest(name=name, level=level):
                    p, uv, t = np.asarray(mesh.p), np.asarray(mesh.uv), np.asarray(mesh.t)
                    wood = (uv[t] >= .5).all(axis=(1, 2))
                    corners = p[t[wood]]
                    middle, top = corners.mean(axis=1), p[:, 1].max()
                    # AC's winding: seen from outside, a face's corners run the other way round than in the GLB.
                    normal = np.cross(corners[:, 1]-corners[:, 0], corners[:, 2]-corners[:, 0])
                    # The trunk alone: young firs have boughs at that height too.
                    low = (middle[:, 1] < .15*top) & (np.abs(corners)[..., [0, 2]].max(axis=(1, 2)) < top/20.)
                    axis = np.median(corners[low].reshape(-1, 3), axis=0)
                    foot = p[np.unique(t[wood][low])]
                    if name not in treefx.PASTURE_TREES:
                        inward = (normal[low]*(middle[low]-axis)*[1., 0., 1.]).sum(axis=1) < 0.
                        size = np.linalg.norm(normal[low], axis=1)
                        self.assertGreater(size[inward].sum()/size.sum(), .85)
                    # It reaches the ground and is at least 18 cm thick there, 1 in 70 of the tree's height.
                    self.assertLess(foot[:, 1].min(), .1)
                    self.assertGreater(np.ptp(foot[:, [0, 2]], axis=0).min(), top/70.)
                    # The bark lies away from the atlas's transparent parts, so no small mip cuts holes into it.
                    size = len(alpha)
                    u, v = (uv[t[wood]].reshape(-1, 2)*size).T
                    margin = size//16
                    for du in (-margin, margin):
                        self.assertEqual(alpha[np.clip(v, 0, size-1).astype(int), np.clip(u+du, 0, size-1).astype(int)].min(), 255)

    def test_foliage_shows_its_lit_side_to_the_road(self):
        from scenery import treefx
        for name in treefx.ALPINE_TREES:
            for level, mesh in enumerate(treefx.model(name)[1]):
                with self.subTest(name=name, level=level):
                    p, uv, t = np.asarray(mesh.p), np.asarray(mesh.uv), np.asarray(mesh.t)
                    corners = p[t[~(uv[t] >= .5).all(axis=(1, 2))]]
                    # AC's front: against the GLB's corner order. A driver stands outside the crown and below it.
                    front = -np.cross(corners[:, 1]-corners[:, 0], corners[:, 2]-corners[:, 0])
                    middle = corners.mean(axis=1)
                    out = middle*[1., 0., 1.]
                    out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-6)
                    self.assertGreater(((front*(out-[0., .4, 0.])).sum(axis=1) >= -1e-9).mean(), .99)

    def test_the_side_a_twig_card_is_seen_from_does_not_turn_it_black(self):
        """A quarter of the cards a driver sees show their back, whose turned normal CSP lights from below: black patches
        that jumped while driving past. The dome light goes by a twig's place in the crown instead."""
        import configparser
        import io
        import zipfile
        from scenery import treefx
        for name in treefx.ALPINE_TREES:
            with zipfile.ZipFile(io.BytesIO(treefx.bin_bytes(name))) as tree:
                ini = configparser.ConfigParser()
                ini.read_string(tree.read("tree.ini").decode())
            self.assertEqual(float(ini["NORMALS"]["SPHERE"]), 1., name)
            self.assertGreater(float(ini["SHADING"]["SUBSCATTERING"]), 0., name)

    def test_no_tree_paints_a_shadow_spot_through_the_mountains(self):
        import zipfile
        from scenery import treefx
        from track import songalpine
        placed = [treefx.placement(name, (6.*k, 0., 0.), 0., 10., .4) for k in range(12)
                  for name in ("alpine_fir", "alpine_maple", "alpenrose_shrub")]
        with tempfile.TemporaryDirectory() as folder:
            songalpine.write(Path(folder), {"trees": placed})
            files = list(Path(folder, "trees").glob("*.bin"))
            self.assertGreater(len(files), 6)
            for file in files:
                with zipfile.ZipFile(file) as tree:
                    ini = tree.read("tree.ini").decode()
                self.assertIn("[FAKE_SHADOW]\nSIZE=1.0\nOPACITY=0.0", ini, file.name)
                treefx.read_bin(file)

    def test_a_long_road_keeps_rock_finer_than_the_coarse_grid(self):
        from track import songalpine
        # A four-minute song's route of 8.5 km covers 754 x 399 cells of 10 m; its rock showed rows of diamonds.
        self.assertEqual(songalpine._fine_step(754*399), 2)
        self.assertEqual(songalpine._fine_step(60_000), songalpine.FINE)

    def test_the_road_atlas_carries_no_stripes_of_its_making(self):
        from track import songalpine
        # Five lanes of 2560 pixels stretched to 4096 blurred every third column, and JPEG blocks of 8 pixels showed in
        # the normal map.
        for data in songalpine.road(5):
            image = Image.open(io.BytesIO(data)).convert("RGB")
            self.assertTrue(all(side & (side-1) == 0 for side in image.size), image.size)
            grain = np.abs(np.diff(np.asarray(image, "f")[:1024].mean(axis=2), axis=1)).mean(axis=0)
            wave = np.abs(np.fft.rfft((grain/grain.mean()-1.)*np.hanning(len(grain))))/len(grain)*4
            self.assertLess(wave[len(grain)//20:].max(), .06)         # every period up to 20 pixels

    def test_the_road_does_not_shade_itself(self):
        from track import kn5, songalpine
        # Shadow maps of a flat road in daylight shade it in curved stripes, which wander along while driving.
        nodes = [kn5.Node(2, name, 1, cast_shadows=1) for name in
                 ("1ROAD_deck_music", "1ROAD_deck_music_3", "1PIT_music_lane", "nocol_alpine_gate")]
        songalpine.lay_flat(nodes)
        self.assertEqual([n.cast_shadows for n in nodes], [0, 0, 0, 1])

    def test_the_road_normal_map_shows_no_compression_blocks(self):
        from track import songalpine
        # BC1 kept four pixels square of the grain's normals at a time on one line of colours: a
        # grid that grew stronger with every smaller level.
        raw = dict(songalpine.road_material(5)[1])["song_road_nm.dds"]
        self.assertEqual(raw[84:88], b"DX10")
        (height, width), offset = np.frombuffer(raw[12:20], "<u4"), 148
        for level in range(6):
            header = bytearray(raw[:148])
            header[12:24] = b"".join(int(n).to_bytes(4, "little") for n in (height, width, width*height))
            header[28:32] = (1).to_bytes(4, "little")
            pixels = np.asarray(Image.open(io.BytesIO(bytes(header)+raw[offset:offset+width*height])).convert("RGB"), "f")
            for axis in (0, 1):
                step = np.abs(np.diff(pixels[..., :2], axis=axis)).mean(axis=(1-axis, 2))
                step = step[:len(step)//4*4].reshape(-1, 4).mean(axis=0)
                self.assertLess(np.ptp(step), 1.2, level)                    # in 8-bit steps of the normal
            if level == 3:
                self.assertLess(pixels[..., :2].std(), 2.)                   # far away the road is even
            offset, height, width = offset+width*height, height//2, width//2

    def test_the_road_edge_shows_no_lane_paint_beside_the_edge_line(self):
        from track import songalpine
        uv = np.array([[.2, 0.], [.35, 0.], [.5, 0.], [.65, 0.], [.8, 0.]]*2)
        inset = songalpine.edge_inset(uv, 5, 5)
        half = songalpine.LINE_WIDTH/2/(5*4.)
        self.assertTrue((inset[[0, 5], 0] > .2+half).all() and (inset[[4, 9], 0] < .8-half).all())
        np.testing.assert_array_equal(inset[[1, 2, 3, 6, 7, 8]], uv[[1, 2, 3, 6, 7, 8]])

    def test_a_rock_step_slanting_across_the_grid_is_no_staircase(self):
        from track import songalpine
        x, z = np.arange(0., 1201., 10.), np.arange(0., 1201., 10.)
        X, Z = np.meshgrid(x, z)
        y = .75*(.89*X+.45*Z)                                   # one even slope of 37 degrees, its contours across the cells
        with mock.patch.object(songalpine, "FINE_CELLS", 4*120*120), \
                mock.patch.object(songalpine, "furrows", lambda xf, zf, base, seed: (0.*base, 0.*base)), \
                mock.patch.object(songalpine, "_structure",
                                  lambda xf, zf, base, clearance, seed: songalpine._terrace(base, 40., 0., .12, .3)[0]-base):
            xf, zf, yf, _ = songalpine.refine(x, z, y, np.full_like(y, 500.), 7)
        self.assertEqual(xf[1]-xf[0], 5.)
        gz, gx = np.gradient(yf, zf, xf)
        wall = (np.hypot(gx, gz) > 1.2)[8:-8, 8:-8]
        self.assertGreater(wall.mean(), .05)
        turn = np.degrees(np.arctan2(gz, gx)-np.arctan2(.45, .89))[8:-8, 8:-8][wall]
        self.assertLess(turn.std(), 8.)

    def test_cliff_rims_carry_no_comb_of_teeth(self):
        from track import songalpine
        # A riser turns every metre of the ground above it into five to eight: the smallest furrows, three grid cells
        # wide, became rows of spikes 10 to 17 m high along each rim, and the sun drew them as a zigzag.
        x, z = np.arange(0., 1601., 10.), np.arange(0., 1601., 10.)
        y = .6*np.meshgrid(x, z)[1]
        with mock.patch.object(songalpine, "FINE_CELLS", 4*160*160):
            for seed in ("pass", "b", "c"):
                xf, zf, yf, _ = songalpine.refine(x, z, y, np.full_like(y, 500.), seed)
                teeth = np.abs(yf[:, 1:-1]-.5*(yf[:, :-2]+yf[:, 2:]))[20:-20]
                self.assertLess(np.percentile(teeth, 99), 7.)         # a smooth wall across the grid has some too
                gz, gx = np.gradient(yf, zf, xf)
                steep = np.hypot(gx, gz)
                self.assertGreater((steep > np.tan(np.radians(songalpine.CLIFF_ANGLE))).mean(), .08)     # still cliffs,
                self.assertGreater(np.percentile(steep, 99.5), np.tan(np.radians(72.)))                # and steep ones

    def test_old_trees_stand_alone_on_the_pastures(self):
        from track import songalpine
        from scenery import treefx
        x, z = np.arange(0., 2401., 10.), np.arange(0., 2001., 10.)
        clearance = np.abs(np.meshgrid(x, z)[0]-1200.)
        y = np.maximum(clearance-250., 0.)*.5
        weights = np.zeros((4, *y.shape))
        weights[0] = 1.
        placed = songalpine.trees(x, z, y, clearance, weights, "pass")
        at = np.array([[*t["pos"]] for t in placed])
        maple = np.array([t["model"] in treefx.PASTURE_TREES for t in placed])
        self.assertGreaterEqual(maple.sum(), 8)
        self.assertLessEqual(maple.sum(), 60)
        spots = at[maple][:, [0, 2]]
        # Seen from the road, clear of it, on ground a cow can lie on.
        self.assertGreater(np.abs(spots[:, 0]-1200.).min(), songalpine.TREE_CLEAR)
        self.assertLess(np.abs(spots[:, 0]-1200.).max(), 260.)
        others = at[:, [0, 2]]
        for spot in spots:
            distance = np.sort(np.hypot(*(others-spot).T))
            self.assertGreater(distance[1], 15.)

    def test_trees_keep_the_width_they_were_modelled_with(self):
        from track import songalpine
        x, z = np.arange(0., 1201., 10.), np.arange(0., 1001., 10.)
        clearance = np.abs(np.meshgrid(x, z)[0]-600.)
        weights = np.zeros((4, *clearance.shape))
        weights[3] = 1.
        placed = songalpine.trees(x, z, np.zeros_like(clearance), clearance, weights, "pass")
        width = np.array([t["width"] for t in placed if t["model"].startswith("alpine_")])
        self.assertGreater(len(width), 500)
        self.assertGreater(width.min(), .8)
        self.assertLess(width.max(), 1.25)

    def test_neighbouring_trees_differ_in_their_green(self):
        from scenery import treefx
        from track import songalpine
        placed = [treefx.placement("alpine_spruce", (6.*k, 0., 0.), 0., 25., .3) for k in range(2500)]
        batched = songalpine._batched(placed)
        names = [t["model"] for t in batched]
        # At most 1,000 uses of one file (CSP's upload batches), and no two neighbours from the same file.
        self.assertLessEqual(max(names.count(n) for n in set(names)), 1000)
        self.assertTrue(all(a != b for a, b in zip(names, names[1:])))
        with tempfile.TemporaryDirectory() as folder:
            songalpine.write(Path(folder), {"trees": placed})
            atlases = {}
            for name in set(names):
                tree = treefx.read_bin(Path(folder, "trees", name+".bin"))
                atlas = next(n for n in tree["textures"] if n.endswith("_d.png"))
                image = Image.open(io.BytesIO(tree["textures"][atlas])).convert("RGBA")
                # CSP caches textures by filename: one name, one picture.
                self.assertEqual(atlases.setdefault(atlas, image.tobytes()), image.tobytes())
            self.assertEqual(len(atlases), len(songalpine.TINTS))
            self.assertEqual(len(set(atlases.values())), len(songalpine.TINTS))
        # Trees of one wood: neighbours differ by shades, not by salt and pepper.
        brightness = np.array(songalpine.TINTS).mean(axis=1)
        self.assertLess(np.ptp(brightness), .22)

    def test_massif_breaks_into_cliff_bands_and_ledges(self):
        from track import songalpine, songmars
        pit, sides = mountain_pass(200., -.10)
        x, z, y, clearance = songmars.terrain(pit.deck, "pass", rims=sides, world="alpine")
        xf, zf, yf, cf = songalpine.refine(x, z, y, clearance, "pass")
        self.assertLessEqual(max(np.diff(xf).max(), np.diff(zf).max()), 2.6)
        angle = steepness(yf, xf, zf)
        # A uniform mountainside has neither: the massif steps in cliff bands with ledges between them.
        massif = cf > 250.
        self.assertGreater((angle[massif] > 60.).mean(), .06)
        self.assertGreater((angle[massif] < 25.).mean(), .2)
        self.assertEqual(songalpine.refine(x, z, y, clearance, "pass")[2].tobytes(), yf.tobytes())

    def test_beds_differ_in_thickness_up_one_mountainside(self):
        from track import songalpine
        # Eight steps of one height above each other read as rice terraces.
        X, up = np.meshgrid(np.arange(0., 300., 5.), np.arange(0., 700., 2.5))
        with mock.patch.object(songalpine, "_noise_at", lambda u, v, size, rng: np.full(u.shape, .6)):
            for seed in range(6):
                height, _ = songalpine._bands(X, up, up, np.random.default_rng(seed))
                climb = np.gradient(height, 2.5, axis=0)
                self.assertGreater(climb.min(), 0.)
                on = climb[:, 30] > 1.6
                thick = np.diff(up[1:, 30][on[1:] & ~on[:-1]])
                self.assertGreater(len(thick), 6)
                self.assertGreater(thick.std()/thick.mean(), .15)          # .03 with equal beds
                self.assertGreater(thick.min(), 12.)

    def test_each_region_weathers_in_its_own_rock_style(self):
        from track import songalpine, songmars
        pit, sides = mountain_pass(200., -.10)
        x, z, y, clearance = songmars.terrain(pit.deck, "pass", rims=sides, world="alpine")
        xf, zf, yf, cf = songalpine.refine(x, z, y, clearance, "pass")
        weights = songalpine.styles(xf, zf, "pass")
        self.assertEqual(weights.shape, (len(songalpine.STYLES),)+yf.shape)
        np.testing.assert_allclose(weights.sum(axis=0), 1., atol=1e-9)
        dominant = weights.argmax(axis=0)
        massif = cf > 250.
        angle = steepness(yf, xf, zf)
        share = {name: (dominant[massif] == k).mean() for k, name in enumerate(songalpine.STYLES)}
        self.assertGreater(min(share.values()), .05, share)
        # The styles differ in form: Dolomite walls stand steeper than the inclined slabs.
        walls, slabs = (massif & (dominant == list(songalpine.STYLES).index(n)) for n in ("walls", "slabs"))
        self.assertGreater((angle[walls] > 70.).mean(), (angle[slabs] > 70.).mean())
        self.assertGreater(((angle[slabs] > 22.) & (angle[slabs] < 48.)).mean(),
                           ((angle[walls] > 22.) & (angle[walls] < 48.)).mean())

    def test_slabs_are_broad_wherever_the_mountain_lies(self):
        from track import songalpine
        x, z = np.arange(4000., 4900., 2.5), np.arange(-3000., -2100., 2.5)
        X, Z = np.meshgrid(x, z)
        base = .6*(X-4000.)
        height, _ = songalpine._slabs(X, Z, base, np.random.default_rng(4))
        # One dip per mountain: most of it lies in smooth planes, few metres stand in a step. Never a comb of ridges.
        slope = np.abs(np.diff(height, axis=0))/2.5
        self.assertLess((slope > 1.2).mean(), .12)

    def test_ground_near_the_road_keeps_the_coarse_surface(self):
        from track import songalpine, songmars
        pit, sides = mountain_pass(200., -.10)
        x, z, y, clearance = songmars.terrain(pit.deck, "pass", rims=sides, world="alpine")
        xf, zf, yf, cf = songalpine.refine(x, z, y, clearance, "pass")
        step = (len(xf)-1)//(len(x)-1)
        self.assertEqual((len(zf)-1)//(len(z)-1), step)
        near = clearance < songalpine.STRUCTURE[0]
        # The runoff hangs on the coarse grid: its vertices and the midpoints of its cell edges stay where they were.
        np.testing.assert_allclose(yf[::step, ::step][near], y[near], atol=1e-6)
        h = step//2
        edge = (near[:, :-1] & near[:, 1:])
        np.testing.assert_allclose(yf[::step, h::step][edge], ((y[:, :-1]+y[:, 1:])/2)[edge], atol=1e-6)

    def test_cliffs_are_their_own_unstretched_mesh(self):
        from track import songalpine, songmars
        pit, sides = mountain_pass(200., -.10)
        paint, images, nodes = songmars.scenery(pit, *sides, 0, "pass", world="alpine")
        names = [m.name for m in paint]
        ground = names.index("alpine_terrain")
        # A cliff material per rock texture, each with its own photo maps.
        cliffs = [k for k, n in enumerate(names) if n.startswith("alpine_cliff_")]
        self.assertEqual(len(cliffs), len(set(songalpine.STYLES.values())))
        details = {dict((s, n) for s, _, n in paint[k].maps)["txDetailR"] for k in cliffs}
        self.assertEqual(len(details), len(cliffs))
        self.assertLessEqual(details, set(dict(images)))
        tested = {k: 0 for k in (*cliffs, ground)}
        faces = {k: [] for k in cliffs}
        for node in nodes:
            # The runoff banks share the ground material; the terrain tiles are the nocol_alpine_ meshes.
            if node.material not in tested or not node.name.startswith("nocol_alpine_"):
                continue
            p = node.vertices["pos"].astype(float)
            uv = node.vertices["uv"].astype(float)
            t = node.indices.reshape(-1, 3).astype(int)
            normal = np.cross(p[t[:, 1]]-p[t[:, 0]], p[t[:, 2]]-p[t[:, 0]])
            area = np.linalg.norm(normal, axis=1)/2.
            up = np.abs(normal[:, 1])/np.maximum(2.*area, 1e-9)
            if node.material in cliffs:
                repeat = next(q[2] for q in paint[node.material].props if q[0] == "multR")
                metres = songalpine.CLIFFS[list(songalpine.STYLES.values())[cliffs.index(node.material)]][0]
                a, b = ((uv[t[:, k]]-uv[t[:, 0]])*repeat*metres for k in (1, 2))
                stretch = np.abs(a[:, 0]*b[:, 1]-a[:, 1]*b[:, 0])/2./np.maximum(area, 1e-9)
                faces[node.material].append(np.column_stack((area, up, stretch))[area > .01])
            else:
                self.assertTrue(np.all(up >= np.cos(np.radians(songalpine.CLIFF_ANGLE))-1e-6))
            tested[node.material] += len(t)
        for parts in faces.values():
            # Steep faces, mapped along the face: a metre of rock is close to a metre of the scan. The carving tilts single
            # faces away from the plane they were mapped in, so this holds for a rock's walls as a whole.
            area, up, stretch = np.concatenate(parts).T
            self.assertLess(np.average(up, weights=area), np.cos(np.radians(songalpine.CLIFF_ANGLE)))
            low, middle, high = np.percentile(stretch, [2, 50, 98])
            self.assertGreater(low, .4)
            self.assertGreater(middle, .7)
            self.assertLess(high, 1.2)
        self.assertGreater(min(tested[k] for k in cliffs), 500)
        self.assertGreater(tested[ground], sum(tested[k] for k in cliffs))

    def test_ground_and_cliff_wear_one_colour_where_they_meet(self):
        """The border between both meshes zigzags along the grid's triangles: colour and layer must run on across it."""
        from track import songmars
        pit, sides = mountain_pass(200., -.10)
        paint, images, nodes = songmars.scenery(pit, *sides, 0, "pass", world="alpine")
        images = dict(images)
        seen = {}

        def shown(material, uv):
            """What the shader mixes at uv, without the photos' grain: base colour times each layer's mean colour."""
            maps = dict((slot, name) for slot, _, name in material.maps)
            for name in maps.values():
                if name not in seen:
                    seen[name] = np.asarray(Image.open(io.BytesIO(images[name])).convert(
                        "RGBA" if name == maps["txMask"] else "RGB"), "f")

            def at(name):
                pixels = seen[name]
                h, w = pixels.shape[:2]
                return pixels[(uv[:, 1] % 1.*h).astype(int) % h, (uv[:, 0] % 1.*w).astype(int) % w]
            mask = at(maps["txMask"])/255.
            layer = np.stack([seen[maps["txDetail"+c]].mean(axis=(0, 1)) for c in "RGBA"])
            return at(maps["txDiffuse"])/255.*(mask@layer)
        points, seen_size = {"ground": [], "cliff": []}, 4096
        for node in nodes:
            kind = "ground" if node.name.startswith("nocol_alpine_terrain") else "cliff" if node.name.startswith("nocol_alpine_cliff") else None
            if kind:
                uv = node.vertices["uv"].astype(float)
                near = shown(paint[node.material], uv+1.5/seen_size) if kind == "ground" else np.zeros((len(uv), 3))
                points[kind].append(np.column_stack((node.vertices["pos"].astype(float), shown(paint[node.material], uv), near)))
        ground, cliff = (np.concatenate(points[k]) for k in ("ground", "cliff"))
        keys = [np.round(q[:, [0, 2]]*100.).astype(np.int64)@np.array([10_000_000, 1]) for q in (ground, cliff)]
        _, i, j = np.intersect1d(*keys, return_indices=True)
        self.assertGreater(len(i), 2000)
        step = np.abs(ground[i, 3:6]-cliff[j, 3:6]).mean(axis=1)
        grain = np.abs(ground[i, 3:6]-ground[i, 6:]).mean(axis=1)
        self.assertLess(np.median(step), 5.)
        # No more than the rock differs from one pixel of its map to the next.
        self.assertLess(np.percentile(step, 95), 1.3*np.percentile(grain, 95))

    def test_mountains_do_not_shade_themselves_by_day(self):
        """AC draws shadows in rings around the camera: cast by the ground they wander over the rock as a veil."""
        from track import songalpine
        blocks = [b for b in songalpine.CONFIG.split("\n[") if "CAST_SHADOWS = TERRAIN" in b]
        self.assertEqual(len(blocks), 1)
        self.assertTrue(blocks[0].startswith("SHADER_REPLACEMENT_..."))
        self.assertIn("alpine_terrain", blocks[0])
        self.assertIn("alpine_cliff_?", blocks[0])

    def test_photo_grain_fades_with_distance(self):
        """Grain finer than a pixel flickers while driving: each smaller mip level is calmer than plain averaging."""
        from track import songalpine
        rng = np.random.default_rng(1)
        stream = io.BytesIO()
        Image.fromarray(rng.integers(60, 200, (256, 256, 3), "uint8")).save(stream, "PNG")
        raw = songalpine.mipped(stream.getvalue())
        self.assertEqual(int.from_bytes(raw[28:32], "little"), 9)
        offset, side, spread = 128, 256, []
        for _ in range(5):
            size = side*side//2
            header = bytearray(raw[:128])
            header[12:16] = header[16:20] = side.to_bytes(4, "little")
            header[28:32] = (1).to_bytes(4, "little")
            level = np.asarray(Image.open(io.BytesIO(bytes(header)+raw[offset:offset+size])).convert("L"), float)
            spread.append(level.std())
            offset, side = offset+size, side//2
        self.assertLess(spread[3], .95*spread[0]/8.)

    def test_road_of_every_lane_count_has_mip_levels(self):
        from track import songalpine
        for panels in (2, 3, 5, 6):
            _, images = songalpine.road_material(panels)
            for name, raw in images:
                sides = Image.open(io.BytesIO(raw)).size
                self.assertEqual([n & (n-1) for n in sides], [0, 0], (panels, name))
                self.assertEqual(int.from_bytes(raw[28:32], "little"), max(sides).bit_length(), (panels, name))

if __name__ == "__main__":
    unittest.main()
