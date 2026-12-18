"""Both racing layouts keep the projected signals over the existing pit divider."""
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from track import songpit


class SongPitWallTest(unittest.TestCase):
    def test_screens_follow_the_solid_divider_and_leave_both_mouths_open(self):
        for circuit in (False, True):
            with self.subTest(circuit=circuit):
                if circuit:
                    a = np.linspace(0, 2*np.pi, 721)
                    right = np.column_stack((np.cos(a), np.zeros_like(a), -np.sin(a)))
                    centre = 175*right
                else:
                    z = np.arange(songpit.APPROACH+201.)
                    right = np.tile([1., 0., 0.], (len(z), 1))
                    centre = np.column_stack((0*z, 0*z, -z))
                pit = songpit.PitLane(np.stack((centre-6*right, centre, centre+6*right), axis=1), circuit)
                mats, images, nodes = songpit.fittings(pit, 0)
                by_name = {n.name:n for n in nodes}
                collider = by_name["1WALL_music_lane_divider"]
                self.assertFalse(collider.renderable)
                self.assertTrue(any(n.name.startswith("nocol_music_pitwall_body") for n in nodes))
                # Each paired module now faces the road from the right.
                # From entry to exit its magenta half comes first.
                for i, colour in enumerate(("magenta", "cyan")):
                    node = by_name["nocol_music_pitwall_screen_"+colour]
                    mat = mats[node.material]
                    self.assertTrue(node.transparent and mat.blend and not node.cast_shadows)
                    self.assertIn(mat.maps[0][2], dict(images))
                    np.testing.assert_array_equal(np.unique(node.vertices["uv"], axis=0), [[0,0],[0,1],[1,0],[1,1]])
                    centres = np.arange(-94.+4*i, 96., 8.)
                    expected = np.concatenate([pit.points(centres+end, y, 1.75)
                                               for end in (-1.855, 1.855) for y in (.94, 1.78)])
                    actual = node.vertices["pos"]
                    self.assertEqual(len(actual), 96)
                    self.assertLess(np.linalg.norm(expected[:,None]-actual, axis=2).min(axis=1).max(), .001)

    def test_previous_garage_export_does_not_cover_the_new_body(self):
        _, _, parts = songpit._parts("pitlane")
        verts = np.concatenate([v["pos"] for _, v, _ in parts])
        in_wall = (abs(verts[:,2]-8.25)<.38) & (verts[:,1]>.06) & (verts[:,1]<.95)
        self.assertFalse(in_wall.any())

    @unittest.skipUnless(shutil.which("luajit"), "Requires LuaJIT to exercise CSP draw calls")
    def test_scanners_move_in_opposite_directions_and_freeze_on_pause(self):
        stub = """
        local drawn, level, pulses = {}, {}, {}
        function rgb(r,g,b) return {setScaled=function() end} end
        ac={findMeshes=function(name) return {
          size=function() return 1 end, setDepthMode=function() end, setCullMode=function() end,
          setMaterialProperty=function() level[name]=true end} end}
        sim={isPaused=false}
        ac.getSim=function() return sim end
        render={DepthMode={ReadOnly=1}, CullMode={None=1}, BlendMode={AlphaBlend=1},
          setDepthMode=function() end, setCullMode=function() end, setBlendMode=function() end,
          mesh=function(p)
            if p.values.gTravel then pulses[#pulses+1]=p.values.gTravel
            else drawn[#drawn+1]=p.values.gCursor end
          end}
        script={}
        dofile(arg[1])
        script.frameBegin(.01,.01); script.draw3D()
        script.frameBegin(.99,.99); script.draw3D()
        sim.isPaused=true
        script.frameBegin(1.,1.); script.draw3D()
        assert(#pulses==3 and pulses[2]>pulses[1] and pulses[2]==pulses[3])
        assert(#drawn==6 and (drawn[3]-drawn[1])*(drawn[4]-drawn[2])<0)
        assert(drawn[3]==drawn[5] and drawn[4]==drawn[6])
        assert(level.nocol_music_pitwall_screen_cyan and level.nocol_music_pitwall_screen_magenta)
        """
        result = subprocess.run(["luajit", "-", str(ROOT/"src/track/map2lap_pitwall.lua")],
                                input=stub, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
