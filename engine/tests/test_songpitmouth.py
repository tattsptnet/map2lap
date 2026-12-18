"""The pit entry and exit leave the race edge line where it breaks into dashes beside each mouth."""
from pathlib import Path
import shutil
import subprocess
import sys
import io
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from track import songpit, songscenery


def straight_pit(circuit=False):
    """A level 12 m road heading -z, or a 175 m ring, with its pit lane. Pure."""
    if circuit:
        a = np.linspace(0, 2*np.pi, 721)
        right = np.column_stack((np.cos(a), np.zeros_like(a), -np.sin(a)))
        centre = 175*right
    else:
        z = np.arange(songpit.APPROACH+201.)
        right = np.tile([1., 0., 0.], (len(z), 1))
        centre = np.column_stack((0*z, 0*z, -z))
    rows = np.stack((centre-6*right, centre, centre+6*right), axis=1)
    return rows, songpit.PitLane(rows, circuit)


class SongPitMouthTest(unittest.TestCase):
    def test_entry_and_exit_lines_run_from_the_edge_strip_to_the_inner_working_line(self):
        for circuit in (False, True):
            with self.subTest(circuit=circuit):
                _, pit = straight_pit(circuit)
                _, _, nodes = songpit.fittings(pit, 0, line_material=7)
                by_name = {n.name: n for n in nodes}
                strip_middle = -songpit.EDGE_STRIP*6./2
                for name, sign in (("entry", -1), ("exit", 1)):
                    line = by_name["nocol_music_pit_"+name+"_line"]
                    self.assertEqual(line.material, 7)
                    pos = line.vertices["pos"]
                    for x, out in ((songpit.ACCESS_END, strip_middle), (songpit.GARAGE_END, songpit.WORKING_LINES[0])):
                        middle = pit.points(sign*x, 0., out)
                        _, right, _, _ = pit.axes(sign*x)
                        ends = pos[np.argsort(np.linalg.norm(pos-middle, axis=1))[:2]]
                        # Both long edges of the line end here, half its width either side of the middle.
                        across = np.sort((ends-middle) @ right)
                        np.testing.assert_allclose(across, [-songpit.LINE_WIDTH/2, songpit.LINE_WIDTH/2], atol=.005)

    def test_all_pit_lane_paint_glows_in_one_neon_yellow(self):
        rows, pit = straight_pit()
        materials, _, _ = songscenery.scenery(rows.reshape(-1, 3), 0, pit=pit)
        paint = {m.name: i for i, m in enumerate(materials)}["music_pit_paint"]
        glow = dict((p[0], p[3]) for p in materials[paint].props)["ksEmissive"]
        # Bright, red and green with next to no blue, but no brighter than the magenta road edge (3.4): beyond it
        # the tone map washes the yellow out to white.
        self.assertGreater(min(glow[:2]), 1.)
        self.assertLessEqual(max(glow), 3.4)
        self.assertLess(glow[2], .3*min(glow[:2]))
        first = len(materials)
        _, _, nodes = songpit.fittings(pit, first, line_material=paint)
        lines = [n for n in nodes if n.name.startswith(("nocol_music_working_line", "nocol_music_pit_entry_line",
                                                         "nocol_music_pit_exit_line"))]
        self.assertEqual(len(lines), 4)
        self.assertEqual({n.material for n in lines}, {paint})
        painted = np.concatenate([n.vertices["pos"] for n in nodes
                                  if n.name.startswith("nocol_music_garage") and n.material == paint])
        # Every arrow on the lane is painted: the transit chevrons beside the garages too.
        for x, out in ((-88.35, 6.45), (84.45, 6.45), (-125., 2.), (109.4, 5.5), (-112.8, 6.)):
            self.assertLess(np.linalg.norm(painted-pit.points(x, .034, out), axis=1).min(), 1.)

    def test_yellow_paint_outshines_the_cyan_stalls_without_halo_quads(self):
        rows, pit = straight_pit()
        materials, textures, _ = songscenery.scenery(rows.reshape(-1, 3), 0, pit=pit)
        paint = next(m for m in materials if m.name == "music_pit_paint")
        mats, _, nodes = songpit.fittings(pit, len(materials), line_material=materials.index(paint))
        self.assertFalse(any(n.name.startswith("nocol_music_pit_glow") for n in nodes))
        model = songpit.songstructures._model("pitlane")
        cyan = mats[next(i for i, m in enumerate(model.materials) if "Ion cyan" in m["name"])]
        self.assertEqual((paint.shader, paint.blend), (cyan.shader, cyan.blend))
        for key in ("ksAmbient", "ksDiffuse", "ksSpecular", "ksEmissive"):
            index = 3 if key == "ksEmissive" else 1
            yellow, blue = (next(p[index] for p in m.props if p[0] == key) for m in (paint, cyan))
            if key == "ksEmissive":
                self.assertGreater(max(yellow), max(blue))
            else:
                self.assertEqual(yellow, blue)
        red, green, blue = Image.open(io.BytesIO(dict(textures)[paint.maps[0][2]])).convert("RGB").getpixel((0, 0))
        self.assertLess(blue, min(red, green))

    def test_stops_have_overhead_lights_and_arrows_are_ordered_by_distance(self):
        _, pit = straight_pit()
        mats, _, nodes = songpit.fittings(pit, 0)
        lights = next(n for n in nodes if mats[n.material].name == "music_box_light")
        positions = lights.vertices["pos"]
        # Treat the whole diffuser as a single lamp, separate from the next bay.
        clustering = next(line for line in songscenery.BOX_LIGHTING.splitlines() if "CLUSTER_THRESHOLD" in line)
        threshold = float(clustering.split("=")[1])
        self.assertLess(threshold, songpit.BAY/2)
        for stop, _, up, _ in pit.bays():
            head = positions[np.linalg.norm(positions-stop-3.8*up, axis=1) < songpit.BAY/2]
            np.testing.assert_allclose(head.mean(axis=0), stop+3.79*up, atol=.01)
            self.assertLess(np.linalg.norm(np.ptp(head, axis=0)), threshold)
        arrows = next(n for n in nodes if n.name == "nocol_music_garage_arrows")
        x = -arrows.vertices["pos"][:,2]-pit.origin
        stations = arrows.vertices["uv"][:,0]
        self.assertGreater(len(np.unique(stations)), 30)
        np.testing.assert_allclose(x, stations, atol=1.1)
        self.assertLess(stations.min(), -100.)
        self.assertGreater(stations.max(), 100.)

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT needed for CSP script")
    def test_board_holder_keeps_the_authored_side_when_native_crew_is_hidden(self):
        _, pit = straight_pit()
        _, _, parts = songpit.fittings(pit, 0)
        holder = next(n for n in parts if n.name == "M2L_PIT_MARSHAL")
        pos, right, _, forward = next(pit.bays())
        np.testing.assert_allclose(holder.matrix[12:15], pos+4*forward-2*right)
        # Play also updates the script in older installs that still have left-hand pits.
        script = """
local vec = {}
vec.__index = vec
local function v(x) return setmetatable({x=x},vec) end
function vec.__add(a,b) return v(a.x+b.x) end
function vec.__sub(a,b) return v(a.x-b.x) end
function vec.__mul(a,b) return v(a.x*b) end
function vec:dot(b) return self.x*b.x end
function vec:normalize() return self end
for _,offset in ipairs({2,-2}) do
  local mounted, placed = offset
  local player = {size=function() return 1 end, at=function(self) return self end,
    getWorldTransformationRaw=function() return {position=v(mounted)} end,
    setPosition=function(self,p) placed=p.x return self end, setOrientation=function() end}
  sim, script = {carsCount=1}, {}
  ac = {findNodes=function(name)
    if name=='M2L_PIT_MARSHAL' then return player end
    return {size=function() return 0 end}
  end, getCar=function() return {pitTransform={position=v(0),look=v(0),side=v(1)}} end}
  dofile(arg[1])
  script.frameBegin(1)
  assert(placed==offset, 'board holder crossed the pit bay')
  mounted = -offset
  script.frameBegin(1)
  assert(placed==offset, 'keep the original side after an animation')
end
"""
        subprocess.run(["luajit", "-", str(ROOT/"src/track/map2lap_pitcrew.lua")], input=script, text=True, check=True)

    def test_stand_has_seven_lit_lift_pods_above_track_level(self):
        rows, pit = straight_pit()
        centre = rows[:,1]
        left, right = songscenery.field_edges(centre, rows[:,2]-centre)
        mats, _, stand = songpit.grandstand(pit, left, right, 0)
        positions = np.concatenate([n.vertices["pos"] for n in stand])
        self.assertGreater(positions[:,1].min(), .35)  # Clear of the deck throughout the hover cycle.
        model = songpit.songstructures._model("grandstand")
        light = next(i for i, m in enumerate(model.materials) if m["name"] == "Lift / Ion")
        self.assertGreater(max(next(p[3] for p in mats[light].props if p[0]=="ksEmissive")), 1.)
        jets = np.concatenate([n.vertices["pos"] for n in stand if n.material == light])
        # From a 1.35 m eye at a stop, the upper ring should clear the 1.78 m
        # pit wall hologram even at the bottom of the hover cycle.
        eye = pit.points(0., 1.35, 12.)
        wall = pit.points(0., 1.78, 1.75)
        for x in range(-48, 49, 16):
            pod = jets[abs(-jets[:,2]-pit.origin-x) < 8]
            self.assertGreater(len(pod), 0)
            view = pod-eye
            height = eye[1]+(view[:,1]-.28)*(wall[0]-eye[0])/view[:,0]
            self.assertGreater(height.max(), wall[1])

    def test_stand_stays_beyond_the_wall_and_out_of_a_nearby_return(self):
        rows, pit = straight_pit()
        centre, edge = rows[:,1], rows[:,2]-rows[:,1]
        left, right = songscenery.field_edges(centre, edge, pit.width(pit.deck.distance))
        _, _, stand = songpit.grandstand(pit, left, right, 0)
        self.assertTrue(stand)
        for node in stand:
            self.assertLess(node.vertices["pos"][:,0].max(), left[:,0].min())
        # A second road passes behind the left wall, across the proposed seating.
        left[:2] = [[-40.,0.,-700.], [-40.,0.,-900.]]
        right[:2] = left[:2]+[15.,0.,0.]
        self.assertEqual(songpit.grandstand(pit, left, right, 0), ([], [], []))

    def test_no_part_of_the_pit_export_lies_on_the_race_road(self):
        _, pit = straight_pit()
        _, _, nodes = songpit.fittings(pit, 0, line_material=7)
        garage = np.concatenate([n.vertices["pos"] for n in nodes if n.name.startswith("nocol_music_garage")])
        # On this road the race edge beside the pit is at x = 6 and the road lies at smaller x.
        self.assertGreater(garage[:, 0].min(), 6.)

    def test_the_authored_mouth_lines_no_longer_cross_the_road(self):
        for name in ("Entry • continuous edge", "Exit • continuous edge"):
            self.assertTrue(songpit._replaced("pitlane", name))

    def test_the_cyan_edge_is_dashed_beside_both_mouths_and_solid_elsewhere(self):
        rows, pit = straight_pit()
        _, _, nodes = songscenery.scenery(rows.reshape(-1, 3), 0, pit=pit)
        quads = np.concatenate([n.vertices["pos"].reshape(-1, 4, 3) for n in nodes
                                if n.name == "nocol_music_edge"])
        # On this road the station is minus z.
        start, end = np.sort(-quads[:, [0, 3], 2], axis=1).T
        painted = np.zeros(round(pit.deck.distance[-1]*100), bool)
        for a, b in zip(np.round(start*100).astype(int), np.round(end*100).astype(int)):
            painted[a:b] = True
        stations = (np.arange(len(painted))+.5)/100
        u = songpit.ACCESS_END-abs(pit.offset(stations))
        mouth = (u > 0) & (u < songpit.ACCESS_END-songpit.GARAGE_END)
        self.assertTrue(painted[~mouth].all())
        dash = (songpit.ACCESS_END-songpit.GARAGE_END)/21
        np.testing.assert_array_equal(painted[mouth], np.floor(u[mouth]/dash) % 2 == 1)


if __name__ == "__main__":
    unittest.main()
