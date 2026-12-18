"""Install the soundtrack on existing music stages and follow AC's session lifecycle."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from app import musictrack, musicsource


class SongPlaybackTest(unittest.TestCase):
    def test_play_supplies_missing_night_conditions_for_standalone_box_lights(self):
        from track import songscenery
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            marker = folder/musictrack.MARKER
            marker.parent.mkdir()
            marker.write_text(json.dumps(dict(song_id="demo", kind="route")))
            ext = folder/"extension"
            ext.mkdir()
            (ext/"map2lap_song.ogg").touch()
            config = ext/"ext_config.ini"
            original = (songscenery.BOX_LIGHTING + "; custom settings\n").replace("\n", "\r\n").encode()
            config.write_bytes(original)
            before = musictrack._own_config(original)
            musictrack.prepare_playback(folder)
            fixed = config.read_bytes()
            self.assertEqual(fixed.count(b"[INCLUDE: common/conditions.ini]"), 1)
            self.assertTrue(fixed.endswith(original))
            self.assertEqual(musictrack._own_config(fixed), before)
            musictrack.prepare_playback(folder)
            self.assertEqual(config.read_bytes(), fixed)

    def test_existing_orbital_track_gets_the_ring_texture_offline(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            marker = folder/musictrack.MARKER
            marker.parent.mkdir()
            marker.write_text(json.dumps(dict(song_id="demo")))
            ext = folder/"extension"
            ext.mkdir()
            (ext/"map2lap_song.ogg").touch()
            (ext/"map2lap_orbital.lua").touch()
            musictrack.prepare_playback(folder)
            self.assertEqual((ext/"map2lap_plasma.png").read_bytes(),
                             (ROOT/"src/track/map2lap_plasma.png").read_bytes())

    def test_play_refreshes_only_the_original_circuit_lamps(self):
        from scenery import lamps
        from track import songscenery
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            marker = folder/musictrack.MARKER
            marker.parent.mkdir()
            marker.write_text(json.dumps(dict(song_id="demo", kind="circuit")))
            ext = folder/"extension"
            ext.mkdir()
            (ext/"map2lap_song.ogg").touch()
            config = ext/"ext_config.ini"
            # Older Alien builds have no world in their UI metadata.
            old = lamps.config(["music_lamp_glass"], colour="1, 0.39, 0.87", spot=150, range_m=27)
            extra = songscenery.BOX_LIGHTING + "; custom settings\n"
            def save(text):
                return text.replace("\n", "\r\n").encode()
            for gain in (1.4, 6):
                dim = lamps.config(["music_lamp_glass"], colour="1, 0.39, 0.87", spot=118, range_m=16,
                                   cluster_m=4.6, intensity=gain, glass=2.4, specular=.1)
                config.write_bytes(save(dim + extra))
                musictrack.prepare_playback(folder)
                fresh = config.read_bytes()
                self.assertTrue(fresh.endswith(save(old + extra)))
                musictrack.prepare_playback(folder)
                self.assertEqual(config.read_bytes(), fresh)
            custom = save(dim.replace("SPOT = 118", "SPOT = 143") + extra)
            config.write_bytes(custom)
            musictrack.prepare_playback(folder)
            self.assertTrue(config.read_bytes().endswith(custom))

    def test_existing_track_gets_one_script_and_keeps_playing_offline(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            ext = folder / "extension"
            ext.mkdir()
            config = ext / "ext_config.ini"
            config.write_bytes(b"[LIGHT_...]\r\nRANGE=12\r\n")
            musictrack.prepare_playback(folder)
            self.assertEqual(len(list(ext.iterdir())), 1)
            marker = folder / musictrack.MARKER
            marker.parent.mkdir()
            marker.write_text(json.dumps({"song_id": "demo"}))
            audio = folder / "test.ogg"
            audio.write_bytes(b"fixture audio")
            with patch.object(musicsource, "DEMO", audio):
                musictrack.prepare_playback(folder)
            self.assertEqual((ext / "map2lap_song.ogg").read_bytes(), audio.read_bytes())
            with patch.object(musicsource, "playback", side_effect=AssertionError("must work offline")):
                musictrack.prepare_playback(folder)
            self.assertEqual(config.read_bytes().count(b"SCRIPT=map2lap_songfinish.lua"), 1)
            self.assertTrue((ext / "map2lap_songfinish.lua").is_file())
            self.assertTrue((ext / "map2lap_moon.lua").is_file())
            self.assertEqual(config.read_bytes().count(b"SCRIPT=map2lap_moon.lua"), 1)
            from track import songsky
            # The moon script draws the planets of this song: every build and layout of it gets the same sky.
            self.assertEqual((ext / songsky.JSON).read_bytes(), songsky.planet_json("demo"))
            self.assertEqual((ext / songsky.MODELS).read_bytes(), songsky.model_bytes())
            for texture in songsky.TEXTURES:
                self.assertEqual((ext / texture).read_bytes(), (ROOT / "src/track" / texture).read_bytes())
            self.assertIn(b"RANGE=12\r\n", config.read_bytes())
            self.assertEqual(config.read_bytes().count(b"SCRIPT=map2lap_soundtrack.lua"), 1)

    def test_existing_city_updates_its_renderer_and_shader_together_at_play(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            ext = folder/"extension"
            ext.mkdir()
            (ext/"map2lap_song.ogg").touch()
            city = "map2lap_neoncity"
            names = [city + suffix for suffix in (".lua", ".hlsl")] + ["map2lap_roadwear.lua", "map2lap_wet.hlsl"]
            (ext/"map2lap_wet.json").write_text("[[4,8,-23,1,0.5,0.2]]")
            (ext/"map2lap_roadwear.json").write_text('{"wet":true}')
            for name in names:
                (ext/name).write_bytes(b"old")
            (ext/(city+".json")).write_text("{}")
            for _ in range(2):
                musictrack.prepare_playback(folder, "demo")
            for name in names:
                self.assertEqual((ext/name).read_bytes(), (ROOT/"src/track"/name).read_bytes())
            config = (ext/"ext_config.ini").read_bytes()
            self.assertEqual(config.count(b"SCRIPT=map2lap_neoncity.lua"), 1)
            self.assertNotIn(b"SCRIPT=map2lap_neoncity.hlsl", config)
            self.assertEqual(config.count(b"SCRIPT=map2lap_roadwear.lua"), 1)
            self.assertTrue((ext/"map2lap_glints.png").is_file())
            self.assertTrue((ext/"map2lap_glints.json").is_file())

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT needed for CSP script")
    def test_song_finish_feedback_uses_player_lap_and_session(self):
        host = """
local route, mode, target = arg[2]=='route', arg[3], tonumber(arg[4])
local sim = {raceSessionType=mode, currentSessionIndex=0, isReplayActive=false}
local car = {lapCount=0, isRaceFinished=false}
local messages={}
ac={SessionType={Race='race'}, getSim=function() return sim end, getCar=function() return car end,
    getSession=function() return {laps=target} end,
    findNodes=function() return {size=function() return route and 1 or 0 end} end,
    setMessage=function(title, description) table.insert(messages,title..' '..description) end,
    onLapCompleted=function(i, callback) assert(i==0); complete=callback end}
dofile(arg[1])
assert(#messages==0, 'start line should not announce a finish')
car.lapCount=1
complete(0,72834,true,0,1)
assert(messages[1]:find('1:12.834',1,true))
if route then assert(messages[1]:find('Finish'))
else assert(messages[1]:find('Lap 1')) end
if mode=='race' and target==2 then
 assert(messages[1]:find('1/2',1,true) and not messages[1]:find('Race finished',1,true))
 car.lapCount=2; car.isRaceFinished=true
 complete(0,69995,true,0,2)
 assert(messages[2]:find('Race finished',1,true) and messages[2]:find('2/2',1,true))
end
car.lapCount=car.lapCount+1
complete(0,61000,false,1,car.lapCount)
assert(messages[#messages]:find('invalid',1,true))
local count=#messages; sim.isReplayActive=true
complete(0,72000,true,0,1); assert(#messages==count)
"""
        for layout, mode, laps in (("route", "practice", 0), ("circuit", "practice", 0), ("circuit", "race", 2)):
            with self.subTest(layout=layout, mode=mode):
                result = subprocess.run(["luajit", "-", str(ROOT/"src/track/map2lap_songfinish.lua"),
                                         layout, mode, str(laps)], input=host, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_play_upgrades_existing_alien_pits_offline(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            marker = folder/musictrack.MARKER
            marker.parent.mkdir()
            marker.write_text('{"song_id":"demo"}')
            ext = folder/"extension"
            ext.mkdir()
            (ext/"map2lap_song.ogg").touch()
            crew = ext/"map2lap_pitcrew.lua"
            crew.write_text("-- Player only")
            (ext/"ext_config.ini").write_text("[SCRIPT_...]\nSCRIPT=map2lap_pitcrew.lua\n")
            musictrack.prepare_playback(folder)
            self.assertEqual(crew.read_bytes(), (ROOT/"src/track"/crew.name).read_bytes())
            model = ext/"map2lap_ai_marshal.kn5"
            self.assertTrue(model.is_file())
            modified = model.stat().st_mtime_ns
            musictrack.prepare_playback(folder)
            self.assertEqual(model.stat().st_mtime_ns, modified)

    def test_rebuild_keeps_verified_race_line_until_its_driving_inputs_change(self):
        from track import ailinestate, fastlane, songtrack
        with tempfile.TemporaryDirectory() as temp:
            ac = Path(temp)
            tracks = ac/"content/tracks"
            tracks.mkdir(parents=True)
            archive = songtrack.build_song(dict(duration=8., window_dt=1., energy=[.5]*8), "Test lane", ac)

            def build(note="", change_route=False):
                with tempfile.TemporaryDirectory(dir=ac) as stage:
                    folder, length = musictrack.unpack(archive, stage)
                    if note:
                        (folder/"extension/note.txt").write_text(note)
                    if change_route:
                        route = folder/fastlane.ROUTE
                        rows = route.read_text().splitlines()
                        rows[3] = "3 -2"
                        route.write_text("\n".join(rows)+"\n")
                    musictrack.prepare(ac, folder, "demo", len(list(tracks.iterdir())), "route", "space",
                                       generate_ai_line=True, log=lambda _: None)
                    return musictrack.install(ac, folder, "Test lane", length)

            first = build()
            folder = tracks/first["name"]
            self.assertTrue(first["ai_line"])
            points, detail, _ = fastlane.read_lane(folder/fastlane.FILE)
            metres = ailinestate.lane_metres(folder, folder/fastlane.FILE)
            grid = metres <= 0
            # The twenty alternating car positions flank a straight approach to the gate at Z=0.
            self.assertAlmostEqual(metres[0], -161.)
            np.testing.assert_allclose(points["pos"][grid, 0], 0., atol=.001)
            # The lane record stores route metres to the nearest centimetre.
            np.testing.assert_allclose(points["pos"][grid, 2], -metres[grid], atol=.005)
            np.testing.assert_allclose(detail["left"][grid], 6., atol=.001)
            np.testing.assert_allclose(detail["right"][grid], 6., atol=.001)
            # The spline crosses the start gate without a ground probe on the
            # transverse seam between the approach and the first road panel.
            self.assertGreater(np.abs(metres).min(), .1)
            expected = (folder/fastlane.FILE).read_bytes()
            with patch.object(fastlane, "calculate", side_effect=AssertionError("unexpected solve")):
                retry = build()
                self.assertEqual(retry["name"], first["name"])
                self.assertTrue(retry["ai_line"])
                cosmetic = build("lighting update")
                self.assertNotEqual(cosmetic["name"], first["name"])
                current = tracks/cosmetic["name"]
                self.assertEqual((current/fastlane.FILE).read_bytes(), expected)
                self.assertEqual(ailinestate.inspect(current/(current.name+".kn5"), False)["status"], "ready")
            # A changed road needs a fresh solve. Failure must not put the old spline on the new road.
            with patch.object(fastlane, "calculate", side_effect=fastlane.NoLine("changed road")) as solve:
                changed = build("lighting update", change_route=True)
                solve.assert_called_once()
                self.assertFalse(changed["ai_line"])
                self.assertFalse((tracks/changed["name"]/fastlane.FILE).exists())
                manual = tracks/changed["name"]/fastlane.FILE
                manual.parent.mkdir()
                manual.write_bytes(expected)
                fresh = build("lighting update", change_route=True)
                self.assertNotEqual(fresh["name"], changed["name"])
                self.assertFalse(fresh["ai_line"])
                self.assertEqual(manual.read_bytes(), expected)

    def test_song_lap_uses_deck_rows_only_for_the_original_model(self):
        from track import fastlane, songtrack
        with tempfile.TemporaryDirectory() as temp:
            ac = Path(temp)
            tracks = ac/"content/tracks"
            tracks.mkdir(parents=True)
            archive = songtrack.build_song(dict(duration=12., window_dt=1., energy=[.5]*12),
                                           "Lap", ac, kind="circuit", lanes=6)
            folder, length = musictrack.unpack(archive, ac/"stage")
            musictrack.prepare(ac, folder, "demo", 1, "circuit", "space", generate_ai_line=False, log=print)
            installed = musictrack.install(ac, folder, "Lap", length)
            folder = tracks/installed["name"]
            model = folder/(folder.name+".kn5")
            inputs = fastlane.lane_inputs(model, True, print)
            lane = folder/fastlane.FILE
            with patch.object(fastlane, "_local_roads", side_effect=AssertionError("mapped road search")):
                _, metres = fastlane.calculate(model, inputs, True, lane, print)
            points, detail, _ = fastlane.read_lane(lane)
            self.assertEqual(metres[0], 0.)
            self.assertTrue(np.all(np.diff(metres) > 0))
            self.assertGreater(detail["length"][0], 0.)
            self.assertLess(detail["length"][0], 3.)
            self.assertGreaterEqual(min(detail["left"].min(), detail["right"].min()), fastlane.RACING_CLEARANCE)
            np.testing.assert_allclose(np.linalg.norm(detail["normal"], axis=1), 1., atol=1e-6)
            # AC probes the road at the centre and 60 cm to either side. On
            # the straight grid all three used to land on one transverse join.
            joints = fastlane._distances(inputs[0])
            grid = (metres > joints[-1] - 100.) & (metres > 0.)
            self.assertTrue(grid.any())
            self.assertGreater(np.abs(metres[grid, None] - joints).min(), .1)
            for i in range(3):
                hits, _ = fastlane._gate_crossings(np.vstack([points["pos"], points["pos"][0]])[:, [0, 2]],
                                                   inputs[1], f"AC_TIME_{i}")
                self.assertTrue(len(hits))
            with model.open("ab") as stream:
                stream.write(b"modified")
            with patch.object(fastlane, "_calculate", return_value=({}, metres)) as general:
                fastlane.calculate(model, inputs, True, lane, print)
                general.assert_called_once()

    def test_build_installs_mixer_for_content_manager_launches(self):
        with tempfile.TemporaryDirectory() as temp:
            ac = Path(temp)
            (ac / "content/tracks").mkdir(parents=True)
            folder = ac / "map2lap_music_example"
            (folder / "data").mkdir(parents=True)
            (folder / (folder.name + ".kn5")).write_bytes(b"model")
            musictrack.prepare(ac, folder, "demo", 1, "route", "space", generate_ai_line=False, log=print)
            musictrack.install(ac, folder, "Example", 200)
            app = ac / "apps/lua/Map2LapStageMix"
            self.assertTrue((app / "Map2LapStageMix.lua").is_file())
            self.assertIn("LAZY = NONE", (app / "manifest.ini").read_text())

    def test_play_installs_the_lighting_companion_for_a_published_song_track(self):
        with tempfile.TemporaryDirectory() as temp:
            ac = Path(temp)
            app = ac / "apps/lua/Map2LapStageMix/Map2LapStageMix.lua"
            road, song = ac / "content/tracks/m2l_road", ac / "content/tracks/m2l_song"
            for folder in (road, song):
                (folder / "extension").mkdir(parents=True)
            musictrack.prepare_playback(road, ac=ac)
            self.assertFalse(app.exists())
            (song / "extension" / musictrack.STEADY_LIGHT).touch()
            musictrack.prepare_playback(song, ac=ac)
            self.assertTrue(app.is_file())
            self.assertFalse((song / "extension/map2lap_song.ogg").exists())

    @unittest.skipUnless(shutil.which("luajit"), "Requires LuaJIT for CSP lighting")
    def test_steady_light_holds_the_song_clock_at_full(self):
        source = ROOT / "src/track" / musictrack.STEADY_LIGHT
        subprocess.run(["luajit", "-", str(source)], check=True, text=True, input="""
local shared={}
ac={StructItem={key=function(s) return s end,float=function() end,boolean=function() end},SharedNamespace={TrackScript='t'},
    connect=function(spec) shared[spec[1]]=shared[spec[1]] or {} return shared[spec[1]] end}
script={}
dofile(arg[1])
script.frameBegin(.016,.016)
local clock,mix=shared.M2LCanyonSongTime2,shared.Map2LapStageMix
assert(clock.active and clock.position==0 and clock.song==0 and clock.upcoming==0 and mix.musicVolume>0)
""")

    @unittest.skipUnless(shutil.which("luajit"), "Requires LuaJIT for CSP lighting")
    def test_song_hdr_brightness_eases_through_twilight_without_changing_user_exposure(self):
        source = ROOT / "src/acapp/Map2LapStageMix/Map2LapStageMix.lua"
        subprocess.run(["luajit", "-", str(source)], check=True, text=True, input="""
local track, gain
local sim={timeHours=12}
local function noop() end
ac={StructItem={key=noop,float=noop,boolean=noop,string=noop},SharedNamespace={},
    getTrackID=function() return track end, getSim=function() return sim end,
    INIConfig={raceConfig=function() return {get=noop} end},
    FolderID={CurrentTrack=1026}, getFolder=function(id) assert(id==1026) return 'tracks/'..track end,
    connect=noop,onAudioVolumeCalculation=function() mixed=true end,
    setColorCorrection=function(ldr)
      assert(not ldr,'recover highlights before tonemapping')
      return {brightness=function(_,level) gain=level end}
    end}
io.fileExists=function(path) return path=='tracks/m2l_song/extension/map2lap_steadylight.lua' end
for _,name in ipairs({'map2lap_road','m2l_road','m2l_song','ks_monza','map2lap_music_day','map2lap_music_live_12'}) do
  track,script,gain,mixed=name,{},nil,false
  dofile(arg[1])
  local function at(hour)
    sim.timeHours=hour
    if script.update then script.update(.016) end
    return gain or 1
  end
  local day,night=at(12),at(0)
  if track=='map2lap_music_day' or track=='map2lap_music_live_12' or track=='m2l_song' then
    assert(mixed==(track~='m2l_song'),'a published song track has no music to turn the game down for')
    assert(math.abs(day-.84)<.001,'retain daytime headroom')
    assert(math.abs(night-1.15)<.001 and at(20)==night and at(6)==night,'lift song nights')
    local dusk=at(19)
    assert(dusk>day and dusk<night and at(7)==dusk)
  else
    assert(gain==nil,'lighting changed outside Track Songs')
  end
end
""")

    @unittest.skipUnless(shutil.which("luajit"), "Requires LuaJIT for CSP camera")
    def test_live_camera_keeps_the_road_visible_far_from_the_grid(self):
        source = ROOT / "src/acapp/Map2LapStageMix/Map2LapStageMix.lua"
        host = """
local track,near,release,meter
local sim={cameraClipNear=5,timeHours=12}
local function noop() end
local info={station='',data=''}
ac={StructItem={key=function(name) return name end,float=noop,boolean=noop,string=noop},SharedNamespace={},
    connect=function(fields)
      if fields[1]=="Map2LapRadio" then return info end
      if fields[1]~="Map2LapStageMix" then meter=fields[1] end
      return {energy=.4,bass=.6,active=true}
    end,
    INIConfig={raceConfig=function() return {get=noop} end},onAudioVolumeCalculation=noop,
    getTrackID=function() return track end,getSim=function() return sim end,
    onRelease=function(fn) release=fn end,
    overrideCameraClipPlanes=function(n,f) assert(f==nil); near=n end}
for _,name in ipairs({'map2lap_music_night','map2lap_music_live_1234'}) do
  track,script=name,{}
  dofile(arg[1])
  script.update(.016)
  if name=='map2lap_music_night' then assert(not near)
  else
    assert(near and near<=.1,'adaptive near plane cuts off the live road')
    assert(meter=="Map2LapLiveRoad","display and road must read the same live levels")
    local drawn={}
    function vec2(x,y) return setmetatable({x=x,y=y},{__add=function(a,b) return b end}) end
    rgbm=noop
    ac.setWindowSizeConstraints=noop
    ui={getCursor=function() return vec2(0,0) end,drawRectFilled=noop,
      dwriteDrawText=function(t) drawn[#drawn+1]=t end}
    ui.Alignment={Start=0}; ui.dwriteDrawTextClipped=ui.dwriteDrawText
    script.windowEnergy()
    assert(#drawn==2,'local music must keep the compact meter')
    info.station='I Love Radio'
    info.data="128|I LOVE RADIO|StreamTitle='Tiësto - Live';"
    script.windowEnergy()
    assert(table.concat(drawn):find('Tiësto %- Live'),'missing StreamTitle in radio HUD')
    assert(table.concat(drawn):find('128 kbps') and table.concat(drawn):find('BASS  60%%'))
    info.data="128|I LOVE RADIO|StreamTitle='Break';isAd='1';Duration='00:15'"
    drawn={}
    script.windowEnergy()
    assert(table.concat(drawn):find('Ad  1') and table.concat(drawn):find('00:15'))
    info.data="128|I LOVE RADIO|StreamTitle='';"
    drawn={}
    script.windowEnergy()
    assert(table.concat(drawn):find('No StreamTitle') and table.concat(drawn):find('Ad  —'),'stale break data')
    release()
    assert(not near,'camera override leaked')
  end
end
"""
        subprocess.run(["luajit", "-", str(source)], input=host, text=True, check=True)

    @unittest.skipUnless(shutil.which("luajit"), "Optional LuaJIT test runtime")
    def test_start_line_pause_resume_restart_and_song_end(self):
        host = """
script = {}
sim = {isSessionStarted=true}
car = {position={z=4}}
local songGain, gameGain = tonumber(arg[3]), tonumber(arg[4])
local loaded, started, disposed, timeline, seeks = 0, 0, 0, 0, {}
local published
package.preload['shared/utils/playing']=function()
  return {setCurrentlyPlaying=function(details) published=details end}
end
local valid, ready, volume = true, false, .65
local lastEvent, master
local shared = {musicVolume=0, gameGain=0}
function io.relative(file) return "track/extension/"..file end
ac = {AudioEvent={}, AudioChannel={Track='track'}, SessionType={Practice=1, Race=3, Hotlap=4}}
local route = true
function ac.findNodes(name)
  assert(name=='AC_AB_FINISH_L')
  return {size=function() return route and 1 or 0 end}
end
ac.INIConfig = {raceConfig=function() return {get=function(_, section, key, default)
  assert(section=="MAP2LAP_AUDIO")
  if key=="SONG_GAIN" then return songGain elseif key=="GAME_GAIN" then return gameGain end
  if key=="SHUFFLE" then return shuffle or default end
  if key=="OFF" then return off or default end
  error(key)
end} end}
ac.StructItem = {key=function(name) return name end, float=function() end, boolean=function() end, string=function() end}
ac.SharedNamespace = {TrackScript='track_script'}
local neon = {}
function ac.connect(spec) return spec[1]=="M2LCanyonSongTime2" and neon or shared end
local lights=0
function ac.setHeadlights(on) assert(on); lights=lights+1 end
function ac.findMeshes(name) return {size=function() return 1 end,setVisible=function(_,visible) assert(visible==false) end} end
function ac.getSim() return sim end
function ac.getTrackID() return 'map2lap_music_night' end
function ac.onAudioVolumeCalculation(fn) master=fn end
function ac.getAudioVolume(name) assert(name=='map2lap/Stage music'); return volume end
function ac.isAudioReady() return ready end
function ac.getTrackName() return 'Night Drive' end
function ac.onRelease(fn) shutdown=fn end
function ac.onSessionStart(fn) restart=fn end
function ac.onCarJumped(i,fn) jump=fn end
function ac.AudioEvent.fromFile(p)
  loaded=loaded+1
  assert(p.use3D==false and p.loop==true)
  valid=true
  assert(p.filename=="track/extension/map2lap_song.ogg")
  lastEvent = {start=function() started=started+1 end,dispose=function() disposed=disposed+1 end,
    seek=function(_,v) table.insert(seeks,v) end, getTimelinePosition=function() return timeline end, getDuration=function() return 90 end,
    isValid=function() return valid end,setVolumeChannel=function() end}
  return lastEvent
end
function tick() script.frameBegin(.02,.02) end
dofile(arg[1])
dofile(arg[2])
sim.timeHours=22; sim.isWeatherFXActive=true; sim.isSessionStarted=true
script.update(.02); script.update(.02); assert(lights==1, 'night lights switch on once')
sim.timeHours=12; script.update(.02); assert(lights==1)
local gridGain=master(); assert(math.abs(gridGain-gameGain)<.0001)
tick(); assert(loaded==0 and started==0)
ready=true; sim.isInMainMenu=true; sim.isSessionStarted=false
tick(); tick(); assert(loaded==1 and started==0, 'preload the song on the grid')
assert(published==nil and master()==gridGain)
restart(); sim.isInMainMenu=false; sim.isSessionStarted=true
tick(); assert(loaded==1 and started==0)
car.position.z=-1; tick(); tick(); assert(loaded==1 and started==1)
assert(published and published.title=='Night Drive' and published.isPlaying and published.trackDuration==90)
script.frameBegin(180.25,180.25)
assert(published.trackPosition<1 and started==1, 'radio wraps across two loops')
local gain=master(); assert(gain==gridGain)
assert(gain>0 and gain<=1)
tick()
assert(math.abs(lastEvent.volume*gain-1.68*volume*songGain)<.001)
volume=0; tick(); assert(lastEvent.volume==0 and master()==1)
volume=.65; tick(); master()
timeline=33.2; tick(); assert(neon.active and math.abs(neon.position-33.2)<.001)
timeline=2.5; ready=false; sim.isPaused=true; sim.isInMainMenu=true; tick(); tick(); assert(disposed==1 and published==nil and master()==gridGain)
assert(not neon.active); ready=true; sim.isPaused=false; sim.isInMainMenu=false; tick(); assert(started==2 and seeks[#seeks]==2.5)
valid=false; tick(); tick(); assert(started==2)
car.position.z=4; restart(); tick(); car.position.z=-1; tick(); assert(started==3)
sim.isReplayActive=true; tick(); assert(disposed==3)
car.position.z=4; jump(0); sim.isReplayActive=false; tick(); car.position.z=-1; tick(); assert(started==4)
shutdown(); assert(published==nil and master()==gridGain)
restart(); car.position.z=4; tick(); local before=disposed
shutdown(); assert(disposed==before+1, 'release unplayed audio when leaving the grid')
restart(); sim.raceSessionType=ac.SessionType.Race; sim.timeToSessionStart=5000
car.position.z=-1; tick(); assert(started==4, 'silent on red even past the line')
car.position.z=75; sim.timeToSessionStart=1; tick(); assert(started==4)
sim.timeToSessionStart=0; tick(); assert(started==5, 'green starts music with the player on the back row')
sim.timeToSessionStart=-500; car.position.z=-1; tick(); jump(0); tick()
assert(started==5, 'crossing the line or jumping to pits must not restart the race music')
restart(); sim.timeToSessionStart=3000; tick(); assert(started==5)
sim.timeToSessionStart=-15; tick(); assert(started==6, 'restarted race gets its own green')
shutdown()
sim.raceSessionType=ac.SessionType.Practice
restart(); car.position.z=33.6; car.isInPitlane=true; tick()
car.position.z=-1; tick(); assert(started==6, 'silent across the timing line in the pits')
car.position.z=-120; car.isInPitlane=false; tick(); tick()
assert(started==7, 'music starts once on leaving the pit lane')
jump(0); car.position.z=199; car.isInPitlane=true; tick()
car.position.z=20; car.isInPitlane=false; tick()
assert(started==8, 'an older Route exits the pits before the timing line')
restart(); sim.raceSessionType=ac.SessionType.Hotlap
car.position.z=4; tick(); assert(started==8)
car.position.z=-1; tick(); assert(started==9, 'hotlap still starts at the line')
shutdown()
shuffle=1
ac.FolderID={Root=1}
function ac.getFolder(id) assert(id==1);return 'ac' end
local cache='track/extension/map2lap_shuffle/'
function io.load(file)
  if file==cache..'playlist.json' then return 'playlist' end
end
JSON={parse=function(raw)
 if raw=='{}' then return {} end
 assert(raw=='playlist')
 if live then return {track=ac.getTrackID(),stream=streamID,live=true,radio=onAir,duration=30,songs=liveSongs or {}} end
 return {track=ac.getTrackID(),stream=streamID,songs={{title='Other',file='other.ogg'},{title='Third',file='third.ogg'}}}
end}
local loopEvent=ac.AudioEvent.fromFile
local plays={}
function ac.AudioEvent.fromFile(p)
  assert(p.loop==false)
  local e={valid=true}
  function e:start() plays[#plays+1]=p.filename; lastEvent=self end
  function e:isValid() return self.valid end
  function e:dispose() self.valid=false end
  function e:getDuration() return 30 end
  function e:getTimelinePosition() return timeline end
  function e:setVolumeChannel() end
  function e:seek(at) self.seekTo=at end
  return e
end
timeline=0
dofile(arg[1]); tick()
local original='track/extension/map2lap_song.ogg'
assert(plays[1]==original and published.title=='Night Drive')
lastEvent.valid=false; tick()
assert(plays[2]~=original and plays[2] and published.trackPosition==0,'switch when FMOD finishes')
local second=published.title
assert(second=='Other' or second=='Third')
assert(plays[2]==cache..second:lower()..'.ogg' and neon.song>0)
timeline=4; sim.isPaused=true; tick(); sim.isPaused=false; tick()
assert(plays[3]==plays[2] and lastEvent.seekTo==4 and published.title==second,'resume shuffled song')
for i=4,18 do
  lastEvent.valid=false; tick()
  assert(plays[i] and plays[i]~=plays[i-1],'no consecutive repeats')
end
restart();tick()
assert(plays[19]==original and neon.song==0,'restart returns to the track song')
sim.isReplayActive=true; tick(); assert(#plays==19 and not published)
sim.isReplayActive=false; shutdown()
local loadAudio=ac.AudioEvent.fromFile
local random, missed=math.random, false
math.random=function(n) return neon.song==0 and 1 or n end
function ac.AudioEvent.fromFile(p)
  if p.filename==cache..'third.ogg' then missed=true; error('missing recording') end
  return loadAudio(p)
end
dofile(arg[1]);tick();lastEvent.valid=false;tick()
assert(plays[#plays]==cache..'other.ogg')
lastEvent.valid=false;tick()
assert(missed and plays[#plays]==original,'skip missing recording without repeating the previous song')
shutdown()
math.random=random
function ac.AudioEvent.fromFile(p)
  if p.filename~=original then error('cache cleared') end
  if p.loop then
    p.loop=false
    local loop=loadAudio(p)
    loop.fallback=true
    return loop
  end
  return loadAudio(p)
end
dofile(arg[1]);tick();lastEvent.valid=false;tick()
assert(lastEvent.fallback and plays[#plays]==original,'loop original if AC cache disappears')
shutdown()
streamID='1234567812345678'
local channel='AcTools.CSP.Limited.Map2Lap.Music.'..streamID
local control={ready=1,playing=0,epoch=0,ack=0,heartbeat=0,song=0,position_ms=0,upcoming=1}
function ac.writeMemoryMappedFile(name)
  assert(name==channel)
  return control
end
local streams=0
function ac.AudioEvent.fromFile(p)
  assert(p.stream and p.stream.name==channel..'.pcm' and p.stream.size==245824 and not p.use3D)
  streams=streams+1
  local e={valid=true}
  function e:start() self.started=true end
  function e:isValid() return self.valid end
  function e:dispose() self.valid=false end
  function e:setVolumeChannel() end
  lastEvent=e
  return e
end
local streamAudio=ac.AudioEvent.fromFile
timeline=0; car.position.z=20; sim.isInMainMenu=true
dofile(arg[1]); tick()
assert(streams==1 and control.playing==0,'open only a silent stream on the grid')
sim.isInMainMenu=false; car.position.z=-1; tick()
assert(control.playing==1 and published.title=='Night Drive' and lastEvent.volume==1.68*songGain*volume/(shared.gameGain>0 and shared.gameGain or 1))
control.song,control.position_ms,control.upcoming=2,1800,0
tick()
assert(neon.active and neon.song==2 and neon.position==1.8 and published.title=='Third' and streams==1)
sim.isPaused=true; tick()
assert(control.playing==0 and not neon.active and not published and lastEvent.volume==0)
sim.isPaused=false; tick()
assert(control.playing==1 and neon.position==1.8 and published.title=='Third')
restart(); tick()
assert(control.epoch==1 and not neon.active,'do not replay stale samples during reset')
control.ack,control.song,control.position_ms=1,0,0; tick()
assert(neon.active and neon.song==0 and published.title=='Night Drive' and streams==1)
shutdown()
assert(control.playing==0 and not lastEvent.valid)
-- Stale shared memory must not strand a listener on a silent stream.
dofile(arg[1]);tick()
control.song,control.position_ms=1,3200
tick()
local stopped=lastEvent
ac.AudioEvent.fromFile=loadAudio
for i=1,60 do tick() end
assert(not stopped.valid and plays[#plays]==cache..'other.ogg' and lastEvent.seekTo==3.2)
shutdown()
-- A single live recording still goes through PCM and publishes the measured levels.
live=true
control.ready, control.song, control.energy,control.bass=1,0,.7,.2
ac.AudioEvent.fromFile=streamAudio
dofile(arg[1]);tick()
assert(shared.active and shared.energy==.7 and shared.bass==.2)
assert(math.abs(shared.remaining-26.8)<.001,'live PCM countdown')
shutdown()
onAir=true
control.position_ms=120000
control.revision,control.info=2,{}
local details="128|I LOVE RADIO|StreamTitle='Next';"
for i=0,#details do control.info[i]=details:byte(i+1) or 0 end
dofile(arg[1]);tick()
assert(shared.remaining>14 and published.trackDuration==0,'radio has no file countdown')
assert(shared.data==details and shared.station=='Night Drive','broadcast data not relayed')
control.revision,control.info[0]=3,0
tick()
assert(shared.data==details,'partial update exposed')
control.revision=4
tick()
assert(shared.data=='','stale data on reconnect')
shutdown()
onAir=false
-- The file player reserves a road before ending the current recording as well.
liveSongs={{title="Other",file="other.ogg",duration=30}}
control.ready=0
ac.AudioEvent.fromFile=loadAudio
timeline=18
dofile(arg[1]);tick()
assert(neon.upcoming==1 and shared.active and shared.remaining==12)
lastEvent.valid=false; timeline=0; tick()
assert(neon.song==1 and neon.upcoming==0 and shared.remaining==30)
liveSongs=nil
shutdown()
assert(not shared.active)
ac.AudioEvent.fromFile=loadAudio
live=false
-- A missing worker must still play the original.
control.ready=0
dofile(arg[1]);tick();assert(plays[#plays]==original);shutdown()
shuffle=0
ac.AudioEvent.fromFile=loopEvent
route=false; dofile(arg[1]); sim.raceSessionType=ac.SessionType.Practice
car.position.z=33.6; car.isInPitlane=true; tick()
car.position.z=-1; tick(); assert(started==10, 'closed layouts still start at the line')
shutdown()
off=1
local before=loaded
dofile(arg[1]); tick(); tick()
assert(loaded==before and not neon.active and published==nil, 'Off must not load or announce the recording')
"""
        for song, game in ((1, .5), (0, 1), (.5, .75), (1, .1)):
            with self.subTest(song=song, game=game):
                result = subprocess.run(["luajit", "-", str(ROOT / "src/track/map2lap_soundtrack.lua"),
                                         str(ROOT / "src/acapp/Map2LapStageMix/Map2LapStageMix.lua"), str(song), str(game)],
                                        text=True, input=host, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
