"""Traffic density and a player's lateral clearance on a song road."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from app import musictrack
from track import songtraffic


class SongTrafficTest(unittest.TestCase):
    def test_oncoming_follows_the_painted_panels_through_both_tapers(self):
        from track import songtrack
        d = np.arange(0., 2201., 2.)
        centre = np.column_stack((d*0, d*0, -d))
        right = np.array([.96, .28, 0.])
        for usual in range(2, 7):
            panels = usual+2
            counts = [usual, max(2, usual-1), usual+1, usual]
            width = np.interp(d, [0, 300, 480, 900, 1080, 1600, 1780, 2200], np.repeat(counts, 2))
            u = songtrack.panel_u(width, usual, panels)
            for pitch in (4., 5.):
                with self.subTest(lanes=usual, pitch=pitch):
                    plan = songtraffic.plan(centre, right*width[:, None]*pitch/2, False, usual, pitch)
                    session = songtraffic.upgrade(plan, oncoming=True)
                    for source, lane in zip(plan["lanes"], session["lanes"], strict=True):
                        path = np.array(lane["points"])
                        reverse = path[0, 2] < path[-1, 2]
                        # Switching direction must never slide a car across the paint.
                        np.testing.assert_array_equal(path[::-1] if reverse else path, source["points"])
                        panel = np.interp(-path[:, 2], d, u[:, 1])*panels + path@right/pitch
                        signed = panel - panels//2
                        self.assertTrue(np.all(signed < 0) if reverse else np.all(signed > 0))
                        np.testing.assert_allclose(panel, np.full(len(panel), np.floor(panel[0])+.5), atol=.001)

    def test_oncoming_keeps_the_extra_lane_forward_at_every_width(self):
        z = np.arange(0., 3202., 2.)
        centre = np.column_stack((z*0, z*0, -z))
        for usual in range(2, 7):
            with self.subTest(usual=usual):
                counts = [usual, max(2, usual-1), usual, usual+1, usual]
                width = np.interp(z, [0, 400, 600, 1100, 1300, 1800, 2000, 2500, 2700, 3200],
                                  np.repeat(counts, 2)*2.)
                plan = songtraffic.plan(centre, np.column_stack((width, z*0, z*0)), False, usual)
                session = songtraffic.upgrade(plan, oncoming=True)
                paths = {l["id"]: np.array(l["points"]) for l in session["lanes"]}
                for lane in session["lanes"]:
                    path = paths[lane["id"]]
                    direction = np.sign(path[-1, 2]-path[0, 2])
                    self.assertTrue(np.all(direction*np.diff(path[:, 2]) > 0))
                    self.assertLess(np.max(np.abs(np.diff(path[:, 0]))), 1.5)
                    for key, end in (("songOpen", 0), ("songMerge", -1)):
                        if key in lane.get("params", {}):
                            neighbour = paths[lane["params"][key]]
                            self.assertEqual(direction, np.sign(neighbour[-1, 2]-neighbour[0, 2]))
                            ordered = neighbour[::int(-direction)]
                            x = np.interp(-path[end, 2], -ordered[:, 2], ordered[:, 0])
                            self.assertAlmostEqual(abs(path[end, 0]-x), 4, delta=.2)
                for station, count in zip((150, 800, 1500, 2200, 3000), counts):
                    crossed = sorted((p[np.argmin(abs(p[:, 2]+station)), 0], p[0, 2] < p[-1, 2])
                                     for p in paths.values() if min(-p[:, 2]) <= station <= max(-p[:, 2]))
                    self.assertEqual([bool(reverse) for _, reverse in crossed], [i < count//2 for i in range(count)])
                    np.testing.assert_allclose([x for x, _ in crossed], 4*(np.arange(count)-(count-1)/2), atol=.01)

    def test_oncoming_lap_has_continuous_loops_and_reversed_merge_ends(self):
        a = np.linspace(0, 2*np.pi, 1201)
        unit = np.column_stack((np.sin(a), a*0, np.cos(a)))
        width = np.interp(a, [0, 1, 1.5, 3, 3.5, 2*np.pi], [10, 10, 7.5, 7.5, 10, 10])
        plan = songtraffic.plan(unit*300, unit*width[:, None], True, 4, 5.)
        session = songtraffic.upgrade(plan, oncoming=True)
        self.assertEqual(sum(l["loop"] for l in session["lanes"]), 3)
        for source, lane in zip(plan["lanes"], session["lanes"]):
            expected = source["points"][::-1] if lane["id"] <= 2 else source["points"]
            self.assertEqual(lane["points"], expected)
        self.assertEqual(session["lanes"][0]["params"], {"songOpen": 2, "songMerge": 2})

    def test_oncoming_extra_forward_lane_stays_connected_across_timing_line(self):
        a = np.linspace(0, 2*np.pi, 1201)
        unit = np.column_stack((np.sin(a), a*0, np.cos(a)))
        width = np.interp(a, [0, 1, 1.7, 3, 3.7, 2*np.pi], [7.5, 7.5, 5, 5, 7.5, 7.5])
        plan = songtraffic.plan(unit*300, unit*width[:, None], True, 3, 5.)
        session = songtraffic.upgrade(plan, oncoming=True)
        oncoming, forward, extra = session["lanes"]
        self.assertEqual(extra["params"], {"songOpen": forward["id"], "songMerge": forward["id"]})
        for lane, radius, direction in ((extra, 305, 1), (oncoming, 295, -1), (forward, 300, 1)):
            path = np.array(lane["points"])
            i = np.argmin(np.linalg.norm(path-[0, 0, radius], axis=1))
            np.testing.assert_allclose(path[i], [0, 0, radius], atol=.01)
            self.assertGreater(direction*(path[(i+1) % len(path), 0]-path[i-1, 0]), 0)

    def test_oncoming_swaps_open_and_merge_at_route_gates(self):
        z = np.arange(0., 1502., 2.)
        width = np.interp(z, [0, 300, 500, 1000, 1200, 1500], [8, 8, 6, 6, 8, 8])
        plan = songtraffic.plan(np.column_stack((z*0, z*0, -z)), np.column_stack((width, z*0, z*0)), False, 4)
        session = songtraffic.upgrade(plan, oncoming=True)
        self.assertEqual(session["lanes"][0]["params"], {"songOpen": 3})
        self.assertEqual(session["lanes"][1]["params"], {"songMerge": 3})
        plan["intersections"][0]["name"] = "Custom crossing"
        with self.assertRaises(ValueError):
            songtraffic.upgrade(plan, oncoming=True)

    def test_session_replaces_only_song_tapers_and_preserves_the_original_plan(self):
        z = np.arange(0., 1600., 2.)
        centre = np.column_stack((z*0, z*0, -z))
        width = np.interp(z, [0, 200, 380, 600, 780, 1000, 1180, 1400, 1580], [6, 6, 4, 4, 6, 6, 8, 8, 6])
        plan = songtraffic.plan(centre, np.column_stack((width, z*0, z*0)), False)
        self.assertEqual(len(plan["intersections"]), 4)
        original = json.dumps(plan)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, "track")
            (folder/"data").mkdir(parents=True)
            source = folder/"data/traffic.json"
            source.write_text(original)
            settings = musictrack.prepare_traffic(tmp, folder, 120)
            session = json.loads((folder/"data"/settings["PLAN"]).read_bytes())
            self.assertEqual(source.read_text(), original)
            mode = Path(tmp, "extension/lua/new-modes/map2lap-traffic")
            self.assertTrue((mode/"lamps.lua").is_file())
            self.assertTrue((mode/"incidents.lua").is_file())
            self.assertTrue((mode/"merge.lua").is_file())
            self.assertTrue((mode/"bends.lua").is_file())
        self.assertEqual(session["intersections"], [])
        self.assertEqual([lane.get("params", {}) for lane in session["lanes"]],
                         [{"songOpen": 2, "songMerge": 2}, {}, {}, {"songMerge": 3}, {"songOpen": 3}])
        self.assertEqual([lane["points"] for lane in session["lanes"]], [lane["points"] for lane in plan["lanes"]])
        plan["intersections"][0]["name"] = "Custom crossing"
        self.assertIsNone(songtraffic.upgrade(plan))

    def test_taper_on_a_lap_connects_to_the_continuous_lane_across_the_timing_line(self):
        a = np.linspace(0, 2*np.pi, 721)
        unit = np.column_stack((np.sin(a), a*0, np.cos(a)))
        width = np.interp(a, [0, 1, 2, 4, 5, 2*np.pi], [7.5, 7.5, 5, 5, 7.5, 7.5])
        plan = songtraffic.plan(unit*200, unit*width[:, None], True)
        session = songtraffic.upgrade(plan)
        self.assertEqual(session["intersections"], [])
        self.assertEqual(session["lanes"][2]["params"], {"songOpen": 2, "songMerge": 2})
        self.assertTrue(session["lanes"][1]["loop"])
        self.assertEqual(len(plan["intersections"]), 2)

    def test_route_traffic_runs_from_the_approach_through_the_grid_and_pit_exit(self):
        from track import kn5, songline, songtrack, songtraffic
        analysis = dict(duration=12., window_dt=1., energy=[.8]*12, bpm=125.)
        with tempfile.TemporaryDirectory() as temp:
            archive = songtrack.build_song(analysis, "Traffic", temp, kind="route")
            with ZipFile(archive) as source:
                source.extractall(temp)
            folder = Path(temp, "content/tracks", archive.stem)
            model = kn5.read(folder/(archive.stem+".kn5"))
            nodes = {n.name: n for n in model["root"].children}
            plan = json.loads((folder/"data/traffic.json").read_text())
            lanes = plan["lanes"]
            route = np.loadtxt(folder/"data/map2lap_route.txt")

        # A Route heads along -Z. Only the traffic and the drivable road extend behind the grid.
        np.testing.assert_allclose(route[0], [0., 0.])
        self.assertAlmostEqual(nodes["AC_AB_START_L"].matrix[14], 0.)
        self.assertAlmostEqual(nodes["AC_START_0"].matrix[14], 4.)
        with self.subTest("pit timing"):
            self.assertAlmostEqual(nodes["AC_PIT_0"].matrix[14], 33.6, places=3)
            bay = nodes["AC_PIT_0"].matrix[12]
            self.assertGreater(bay, 6.)
            self.assertGreater(nodes["AC_AB_START_R"].matrix[12], bay)
            self.assertAlmostEqual(nodes["AC_AB_START_L"].matrix[12], -6.)
            # The first lane a driver joins from the right must travel down -Z.
            paths = [np.array(lane["points"]) for lane in songtraffic.upgrade(plan, oncoming=True)["lanes"]]
            exit_paths = [p[np.abs(p[:, 2]+140) < 20] for p in paths]
            directions = {round(p[0, 0]): np.sign(p[-1, 2]-p[0, 2]) for p in exit_paths if len(p) > 1}
            self.assertEqual(directions[max(directions)], -1)
            self.assertEqual(directions[min(directions)], 1)
            wall = nodes["1WALL_music_lane_divider"].vertices["pos"]
            np.testing.assert_allclose([wall[:, 2].min(), wall[:, 2].max()], [-96., 96.])
        with self.subTest("road"):
            deck = songline._deck({n.name+"/0": (None,n.vertices["pos"],None,n.indices.reshape(-1,3))
                                   for n in nodes.values() if n.name.startswith("1ROAD_deck_music")})
            np.testing.assert_allclose(deck[0, :, 2], 800.)
        with self.subTest("traffic"):
            paths = [np.array(lane["points"]) for lane in lanes if lane["points"][0][2] == 800.]
            self.assertEqual(sorted(path[0, 0] for path in paths), [-4., 0., 4.])
            for path in paths:
                first = np.flatnonzero(path[:, 2] < -159.6)[0]
                segment = path[:first+1]
                self.assertTrue(np.any(segment[:, 2]-nodes["AC_PIT_0"].matrix[14] > 400.))
                np.testing.assert_allclose(segment[:-1, 0], path[0, 0])
                self.assertTrue(np.all(np.diff(segment[:, 2]) < 0))
                self.assertLess(np.max(-np.diff(segment[:, 2])), 12.)
            np.testing.assert_allclose(paths[-1][-1, 2], route[-1, 1], atol=.001)

    def test_only_routes_use_a_one_kilometre_radius_for_recycling_and_driver_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            ac = Path(tmp)
            folder = ac/"track"
            (folder/"data").mkdir(parents=True)
            for kind in ("route", "circuit", "highway"):
                with self.subTest(kind=kind):
                    (folder/musictrack.MARKER).write_text(json.dumps(dict(kind=kind)))
                    lanes = [dict(points=[[x, 0, 0], [x, 0, -5000]], loop=kind != "route") for x in (-4, 0, 4)]
                    (folder/"data/traffic.json").write_text(json.dumps(dict(lanes=lanes)))
                    settings = musictrack.prepare_traffic(ac, folder, 200)
                    if kind == "route":
                        self.assertEqual(settings.get("DESPAWN_M"), "1000")
                        self.assertEqual(settings["DRIVERS"], "40")
                    else:
                        self.assertNotIn("DESPAWN_M", settings)
                        self.assertEqual(settings["DRIVERS"], "60")

    def test_existing_two_lane_track_gets_three_loops_and_length_scaled_density(self):
        with tempfile.TemporaryDirectory() as tmp:
            ac = Path(tmp)
            folder = ac/"track"
            (folder/"data").mkdir(parents=True)
            a = np.linspace(0, 2*np.pi, 140, endpoint=False)
            unit = np.column_stack((np.sin(a), a*0, np.cos(a)))
            lanes = [dict(name=name, points=(radius*unit).tolist(), loop=True)
                     for name, radius in (("Left", 95), ("Right", 105))]
            original = json.dumps(dict(lanes=lanes))
            (folder/"data/traffic.json").write_text(original)
            for preset, spacing in musictrack.TRAFFIC_SPACING.items():
                with self.subTest(preset=preset):
                    settings = musictrack.prepare_traffic(ac, folder, spacing)
                    plan = json.loads((folder/"data"/settings["PLAN"]).read_text())
                    self.assertEqual(len(plan["lanes"]), 3)
                    self.assertAlmostEqual(songtraffic.lane_metres(plan["lanes"]), 600*np.pi, delta=2)
                    self.assertEqual(int(settings["DRIVERS"]), round(600*np.pi/spacing))
            self.assertEqual((folder/"data/traffic.json").read_text(), original)

    def run_mode(self, scenario, multiplier="1", *radius):
        """Run a Lua scenario against the music mode with a minimal CSP session."""
        setup = """
local dir = arg[1]
package.path = dir..'/?.lua;'..package.path
local lane, options, captured = {}, {}, {}
function lane:initialize(def) self.id = def.id end
function lane:finalize() captured.limit = self.edgesMeta[1].speedLimit end
-- A newly created CSP body collides at the world origin until detached.
local bodies = {}
local carPhysics = setmetatable({}, {__call = function(_, def)
  local body = {active = true, definition = def}
  table.insert(bodies, body)
  return body
end})
function carPhysics.prepare(def) carPhysics(def) end
function carPhysics.release(body) body.active = false end
package.loaded.TrafficCarPhysics = carPhysics
package.loaded.TrafficLane = lane
local car = {}
function car:crashed() return self._crashed end
function car:getSpeedKmh() return self._speedKmh end
function car:getPosRef() return self._transform.position end
function car:update() end
function car:repaintFor() self.active=true end
function car:releaseFullLOD() self._fullLOD=nil end
function car:release() self:releaseFullLOD(); self.active=false end
function car:freeDistanceTo() return 10 end
package.loaded.TrafficCar = car
local driver = {}
function driver:update(dt)
  if self.step then self:step(dt) end
end
function driver:updateAwareness() end
function driver:updateTargetSpeed() self._targetSpeed = self.stock end
package.loaded.TrafficDriver = driver
package.loaded.LaneChangeManeuver = {}
local tags = {LaneCursorCarInFront={}, LaneCursorLoopAround={}, Blocking={}, IntersectionCarInFront={}}
package.loaded.DistanceTags = tags
local config = {despawnDistance=1500, distantSpawnFrom=400, distantSpawnTo=1000}
package.loaded.TrafficConfig = config
package.loaded.ManeuverBase = {}
package.loaded['shared/sim/traffic'] = {run = function(params)
  options = params
  return {update=function(dt) captured.dt=dt end, draw3D=function() end}
end}
ac = {getSim = function() return {time=100} end, getTrackDataFilename = function(name) return name end,
      INIConfig = {raceConfig = function() return {mapSection = function(_, _, defaults)
        assert(defaults.SPEED_MULT == 1.5, "default music traffic speed")
        defaults.SPEED_MULT = tonumber(arg[2])
        if arg[3] then defaults.DESPAWN_M = tonumber(arg[3]) end
        return defaults
      end} end}}
class = function() return setmetatable({}, {__call=function(c,...)
  local m=setmetatable({}, {__index=c})
  m:initialize(...)
  return m
end}) end
vec3 = function(x,y,z) return {x=x,y=y,z=z,set=function(v,a,b,c) v.x,v.y,v.z=a,b,c end} end
physics = {raycastTrack=function() return -1 end}
script = {}
dofile(dir..'/mode.lua')
"""
        result = subprocess.run(["luajit", "-", str(ROOT/"src/acapp/map2lap-traffic"), multiplier, *radius],
                                input=setup+scenario, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_traffic_interactions(self):
        scenarios = Path(__file__).with_name("song_incidents.lua").read_text(encoding="utf-8")
        for case in ("ground", "tailgating", "headlights", "paint", "brake_lights", "distant_brakes",
                     "speed", "braking", "seam", "decks", "escape", "blocked", "merge",
                     "crosswise", "hazards", "clear_lenses", "cleanup", "alongside", "loop_exit"):
            with self.subTest(case=case):
                self.run_mode(scenarios + f"\ncases.{case}()")

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_mode_preloads_inactive_car_bodies_and_scales_free_flow_speed(self):
        lua = """
assert(config.despawnDistance==(tonumber(arg[3]) or 1500), 'session despawn radius')
assert(config.distantSpawnFrom==400 and config.distantSpawnTo==1000, 'keep CSP spawn radii')
script.simUpdate(.01)
assert(captured.dt==.01, 'traffic runs on the first simulation step, independent of music')
carPhysics.prepare('sedan')
assert(#bodies == 1 and not bodies[1].active, 'preloaded collider blocks the starting line')
lane.finalize({size = 1, edgesMeta = {{speedLimit = 110}}})
assert((options.speedMultiplier or 1) == tonumber(arg[2]), 'model speed')
assert(captured.limit == 110*tonumber(arg[2]), 'lane speed before bend and junction limits')
"""
        for multiplier in ("1", "1.5", "2.25", "3", "3.75"):
            for radius in ([], ["1000"]):
                with self.subTest(multiplier=multiplier, radius=radius):
                    self.run_mode(lua, multiplier, *radius)

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_corner_speed_uses_each_lane_radius_even_at_autobahn_speed(self):
        self.run_mode("""
local function arc(radius)
  local l={size=11,points={},edgesMeta={},edgesLength={}}
  for i=1,l.size do
    local angle=3*i/radius
    l.points[i]={x=radius*math.cos(angle),y=i*i,z=radius*math.sin(angle)}
    l.edgesMeta[i]={speedLimit=110}
    l.edgesLength[i]=3
  end
  lane.finalize(l)
  return {edgeMeta=l.edgesMeta[6]}
end
local d={guide={},stock=412.5,speedy=0}
local function speed()
  driver.updateTargetSpeed(d)
  return d._targetSpeed
end
-- Autobahn gives each profile 55% more grip.
local function cap(r,grip)
  return 3.6*math.sqrt(grip*1.55*9.81*r)
end
for _,r in ipairs({15,19,23,27,50,100,200,400}) do
  d.guide._curCursor=arc(r)
  local easy,sport,fast=cap(r,0.70),cap(r,1.088),cap(r,1.472)
  for i,expected in ipairs({easy,(easy+sport)/2,sport,(sport+fast)/2,fast}) do
    d.speedy=(i-1)/4
    assert(math.abs(speed()-math.min(d.stock,expected))<0.01, 'radius '..r..' driver '..d.speedy)
  end
end
d.speedy=0.5
d.guide={_curManeuver={origin=arc(27),target=arc(15)}}
assert(math.abs(speed()-cap(15,1.088))<0.01, 'entering the tighter lane')
d.guide._curManeuver={origin=arc(15),target=arc(27)}
assert(math.abs(speed()-cap(15,1.088))<0.01, 'leaving the tighter lane')
d.guide.songEndSpeed=12
assert(speed()==12, 'still yield at lane end')
d.stock=-1
assert(speed()==-1, 'keep emergency brake')
""", "3.75")

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_banking_uses_the_deck_slope_towards_each_turn(self):
        self.run_mode("""
local function corner(direction, bank, grade, miss)
  local l={size=31,points={},edgesMeta={},edgesLength={}}
  local r=50
  for i=1,l.size do
    local a=3*(i-16)/r
    l.points[i]={x=direction*r*(1-math.cos(a)),y=20,z=-r*math.sin(a)}
    l.edgesMeta[i]={speedLimit=110}
    l.edgesLength[i]=3
  end
  function physics.raycastTrack(from,down,length,hit,n)
    if miss then return -1 end
    assert(from.y>20 and from.y-length<20, 'sample at lane height')
    local c,s=1-direction*from.x/r,-from.z/r
    local scale=math.sqrt(1+bank^2+grade^2)
    n.x=direction*(bank*c+grade*s)/scale
    n.y=1/scale
    n.z=(bank*s-grade*c)/scale
    return from.y-20
  end
  lane.finalize(l)
  physics.raycastTrack=function() error('road samples belong in lane setup') end
  local d={guide={_curCursor={edgeMeta=l.edgesMeta[16]}},stock=110,speedy=0}
  driver.updateTargetSpeed(d)
  return d._targetSpeed
end
for _,direction in ipairs({-1,1}) do
  for _,degrees in ipairs({-6,0,6,15}) do
    local slope=math.tan(math.rad(degrees))
    local expected=3.6*math.sqrt(50*9.81*(0.7+slope)/(1-0.7*slope))
    assert(math.abs(corner(direction,slope,0)-expected)<0.01, 'bank '..degrees..' turn '..direction)
  end
  local flat=corner(direction,0,0)
  assert(math.abs(corner(direction,0,0.10)-flat)<0.01, 'a climb is not banking')
  assert(math.abs(corner(direction,0.1,0,true)-flat)<0.01, 'no hit uses flat road')
  assert(math.abs(corner(direction,-1,0)-flat)<0.01, 'ignore a steep obstacle')
end
""")

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_bend_braking_and_exit_cross_only_a_closed_lane_seam(self):
        self.run_mode("""
local function road(loop)
  local l={loop=loop,points={},edgesMeta={},edgesLength={}}
  local function point(x,z)
    table.insert(l.points,{x=x,y=0,z=z})
    table.insert(l.edgesMeta,{speedLimit=110})
    table.insert(l.edgesLength,3)
  end
  for i=0,199 do point(3*i,0) end
  for i=0,199 do point(600,3*i) end
  for i=0,199 do point(600-3*i,600) end
  for i=0,199 do point(0,600-3*i) end
  l.size=#l.points
  lane.finalize(l)
  return function(i)
    local d={guide={_curCursor={edgeMeta=l.edgesMeta[i]}},stock=110,speedy=0}
    driver.updateTargetSpeed(d)
    return d._targetSpeed
  end
end
local route,lap=road(false),road(true)
assert(route(1)==110 and route(799)==110, 'open ends are separate')
-- From 110 km/h the easy profile starts braking about 115 m before the corner.
assert(lap(700)==110 and lap(770)<110 and lap(770)>lap(790), 'brake before seam')
assert(lap(1)<lap(11) and lap(11)<lap(31) and lap(31)<110, 'gradual exit')
assert(route(170)<110 and route(170)>route(190), 'brake before ordinary bend')
""")

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_following_does_not_repeat_the_bend_penalty_down_the_queue(self):
        self.run_mode("""
local ahead = {speed=50, getSpeedKmh=function(self) return self.speed end, crashed=function() return false end}
local d = {car={turn=0.15}, guide={getMeta=function() return {speedLimit=100} end},
  speedKmh=50, speedy=0.5, maxSpeed=120, pauseFor=0, _optimalBaseMargin=2.5,
  _distanceTag=tags.LaneCursorCarInFront, _nextCar=ahead, _distanceToNext=25}
local function target(stock)
  d.stock=stock
  driver.updateTargetSpeed(d)
  return d._targetSpeed
end
-- The turn limits each car to 80 / 1.6 = 50 km/h. A 25 m gap gives over 1.5 s at 50.
for i=2,12 do
  ahead.speed=target(math.min(80, 2*d._distanceToNext)/1.6)
  assert(math.abs(ahead.speed-50)<0.01, 'bend amplified at car '..i)
end
d.car.turn=0
d._distanceTag=tags.LaneCursorLoopAround
d._distanceToNext=45
ahead.speed=25
local approaching=target(80)
assert(approaching>25 and approaching<80, 'anticipate slower traffic across timing line')
d._distanceToNext=25
assert(target(50)<approaching, 'ease off as gap closes')
ahead.speed=0
assert(target(50)<=50, 'do not accelerate towards a stop')
d.car.turn=0.25
assert(target(25)<=25, 'keep bend braking towards a stationary car')
assert(target(-1)==-1, 'keep emergency brake')
ahead.speed=50
d.car.turn=0
ahead.crashed=function() return true end
assert(target(10)==10, 'leave crashed cars to CSP')
ahead.crashed=function() return false end
d.pauseFor=1
assert(target(0)==0, 'keep forced stop')
d.pauseFor=0
d.guide._curManeuver={}
assert(target(12)==12, 'keep maneuver clearance')
d.guide._curManeuver=nil
for _,tag in ipairs({tags.Blocking, tags.IntersectionCarInFront}) do
  d._distanceTag=tag
  assert(target(8)==8, 'keep player and junction clearance')
end
""")

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_driver_waits_for_the_player_and_resumes_a_mandatory_merge_from_rest(self):
        self.run_mode("""
local closing={totalDistance=500}
lane.initialize(closing,{id=1,params={songMerge=2}})
local dir={dot=function() return 1 end}
local meta={dir=dir,side=dir,allowLaneChanges=true,distanceToNextLink=1e9}
local cursor={lane=closing,edgeMeta=meta,distance=468}
local target={id=2,totalDistance=1000,orderedCars={length=0},edgesMeta={meta,meta},size=2}
function target:worldToPointEdgePos() return 1,0.5 end
function target:pointEdgePosToDistance() return 468 end
function target:startCursorOnEdge() return {lane=self} end
local difference={dot=function() return 4 end,lengthSquared=function() return 16 end}
local pos=setmetatable({closerToThan=function() return true end},{__sub=function() return difference end})
function target:interpolate() return pos end
local player={position=pos,aabbSize={x=2}}
ac.getCar=function() return player end
local guide={_curCursor=cursor}
function guide:stealCurrentLaneCursor() self._curCursor=nil return cursor end
local d={guide=guide,car={_halfWidth=1},grid={lanesMap={[2]=target},lanes={closing,target}},
  pos=pos,speedKmh=0,stock=88,nextSongPass=5000}
guide.driver=d
driver.updateAwareness(d)
driver.updateTargetSpeed(d)
assert(not guide._curManeuver and d._targetSpeed==0, 'wait with enough road left to move over')
player.position={closerToThan=function() return false end}
driver.updateAwareness(d)
driver.updateTargetSpeed(d)
assert(guide._curManeuver.origin==cursor and guide._curManeuver.target.lane==target, 'reserve both lanes')
assert(d._targetSpeed>0, 'resume when player has passed')
""")

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_merge_uses_both_gaps_and_only_requests_room_from_the_follower(self):
        self.run_mode("""
local merge = require('merge')
local function car(speed)
  return {speedKmh=speed, dimensions={front=0.5,rear=4}, guide={}}
end
local driver, ahead, behind=car(90), car(90), car(90)
local lane={totalDistance=1000,loop=true,orderedCars={},findClosestLeftIndex=function() return 2 end}
local cars=lane.orderedCars
cars.length=0
assert(merge.gap(driver,lane,5,0), 'empty lane across timing line')
cars[1]={distance=995,driver=behind}
cars[2]={distance=105,driver=ahead}
cars.length=2
assert(not merge.gap(driver,lane,5,0), 'follower across timing line')
assert(merge.limit(behind.guide,100)>=67.5 and merge.limit(behind.guide,100)<90, 'yield gently')
assert(merge.limit(ahead.guide,100)==math.huge)
assert(merge.limit(behind.guide,1000)==math.huge, 'expired courtesy request')
cars[1].distance=3
cars[2].distance=1
lane.findClosestLeftIndex=function() return 0 end
assert(not merge.gap(driver,lane,5,1000,75))
assert(merge.limit(behind.guide,1100)==math.huge, 'let the car alongside pass when the taper is too close')
cars[2].distance=105
lane.findClosestLeftIndex=function() return 2 end
cars[1].distance=950
assert(merge.gap(driver,lane,5,1000))
behind.speedKmh=180
assert(not merge.gap(driver,lane,5,1000), 'fast approaching follower')
behind.speedKmh=90
cars[2].distance=21
local clear,limit=merge.gap(driver,lane,5,1000)
assert(not clear and limit<90, 'fall behind the car alongside')
driver.speedKmh=0
behind.speedKmh=0
cars[1].distance=1
cars[2].distance=0
lane.findClosestLeftIndex=function() return 0 end
assert(not merge.gap(driver,lane,5,2000))
assert(merge.limit(behind.guide,2000)==math.huge, 'release a car stopped alongside the waiting driver')
lane.loop=false
cars.length=0
assert(merge.gap(driver,lane,5,1000))
assert(merge.endSpeed(140)>90 and merge.endSpeed(55)<90 and merge.endSpeed(30)==0)
""")

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_optional_changes_avoid_hairpins_and_soon_ending_lanes(self):
        self.run_mode("""
local merge=require('merge')
local dot=1
local road={totalDistance=1000,loop=false,getDirection=function()
  return {dot=function() return dot end}
end}
assert(merge.optional(road,800,50))
road.songMerge=2
assert(not merge.optional(road,900,50))
assert(merge.optional(road,500,50))
road.loop=true
road.songMerge=nil
assert(merge.optional(road,990,50))
dot=0.5
assert(not merge.optional(road,990,50), 'hairpin around timing line')
""")

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_oncoming_car_passes_a_player_in_a_separate_lane(self):
        self.run_mode("""
local along, side = {}, {}
local function vector(x,z)
  return setmetatable({x=x,z=z,dot=function(self,axis) return axis==side and self.x or self.z end},
    {__sub=function(a,b) return vector(a.x-b.x,a.z-b.z) end})
end
local meta={dir=along,side=side,distanceToNextLink=1e9}
local road={edgesMeta={meta},worldToPointEdgePos=function() return 1,0 end,
            interpolate=function() return vector(0,0) end}
local cursor={lane=road,edgeMeta=meta,calculateCurrentPosInto=function() return vector(0,0) end}
local self={driver={guide={_curCursor=cursor}},_halfWidth=1,_halfLength=2,
            _transform={look=along,position=vector(0,0)},getPosRef=function() return vector(0,0) end}
local player={position=vector(4,0),velocity=vector(0,-20),look=vector(0,-1)}
local other={car=player,_halfWidth=1,_halfLength=2}
assert(car.freeDistanceTo(self,other)==math.huge,'brakes for oncoming player on separate lane')
player.velocity=vector(-3,-20)
assert(car.freeDistanceTo(self,other)==10,'keep CSP checks if player crosses lane')
player.position=vector(0,0)
assert(car.freeDistanceTo(self,other)==10,'keep head-on clearance')
""")

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_parallel_player_only_blocks_when_the_car_footprints_can_meet(self):
        lua = """
local clear = dofile(arg[1])
-- Lateral separation, lateral speed, and projection of the player's heading
-- onto the traffic lane's tangent and side. Dimensions are half extents.
local function probe(offset, speed, sideways, along)
  return clear(offset, speed, sideways or 0, along or 1, 1, 2.4, 1)
end
assert(probe(4, 0) and probe(-4, 0), 'parallel neighbouring lane')
assert(not probe(0.5, 0), 'same lane')
assert(not probe(2, 0), 'body grazing the lane')
assert(not probe(4, -3) and not probe(-4, 3), 'cutting into the lane')
assert(probe(4, 3), 'moving away')
assert(not probe(2.6, 0, 0.4, 0.92), 'angled body overlaps')
"""
        result = subprocess.run(["luajit", "-", str(ROOT/"src/acapp/map2lap-traffic/clearance.lua")],
                                input=lua, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
