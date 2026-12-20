"""One automatic AC test drive measures actual wheel state, acceleration and braking."""
import configparser
import hashlib
from io import BytesIO
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import server
from app import garage, garagebench as bench, garagephysics, multiplayer
from garage_fixture import make_e30


def sample(t, speed, x, brake=0, jump=0):
    """CSP row with independent measured wheel speeds and a nonzero RPM. Pure."""
    wheels = [v for i in range(4) for v in (speed+i, 3200+i, -1, .2, .043)]
    return (" ".join(map(str, (t, speed, 3210, 3, speed+2, brake, x, 0, jump, *wheels, 0,0,0,0,0,0, .75,-.42,1.2,125, 80,81,82,83)))+"\n").encode()


def drive():
    """Accelerate at 20 km/h each second, then brake from 110 to zero over 33.61 metres. Pure."""
    return b"".join([sample(i/10, 0, 0) for i in range(11)] +
                    [sample(1+i/10, i*2, i*i/36) for i in range(1,56)] +
                    [sample(6.5+i/10, 110-i*5, 3025/36 + 33.61*(1-(1-i/22)**2), 1) for i in range(1,23)])


class Measurements(unittest.TestCase):
    def test_live_dashboard_uses_ac_pedals_g_boost_clutch_and_core_temperatures(self):
        run = bench.Run()
        run.feed(sample(0,40,0,.25))
        data = run.readout()
        self.assertEqual(data["pedals"], [.75,.25])
        self.assertEqual(data["longitudinalG"], -.42)
        self.assertEqual(data["boostBar"], 1.2)
        self.assertEqual(data["clutchSlipRpm"], 125)
        self.assertEqual(data["tyreCoreC"], [80,81,82,83])
        values = list(map(float,sample(.1,40,1).split()))
        values[37:39] = [-1,-1]
        run.sample(values)
        self.assertIsNone(run.readout()["boostBar"])
        self.assertIsNone(run.readout()["clutchSlipRpm"])

    def test_live_slip_is_signed_and_brief_assist_interventions_survive_polling(self):
        run = bench.Run()
        def tick(t, speed, slip, tc, abs_mode):
            values = list(map(float,sample(t,speed,0).split()))
            values[29:35] = [*slip,tc,abs_mode]
            run.sample(values)
            return run.readout()

        frame = tick(0,0,[.8]*4,0,-1)
        self.assertIsNone(frame["slip"])
        self.assertEqual(frame["abs"],"off")
        frame = tick(.1,10,[.02,-.1,.2,.4],1,0)
        self.assertEqual(frame["slip"],[.02,-.1,.2,.4])
        self.assertEqual(len(frame["spin"]),4)
        for t in (.2,.4,.5):
            frame = tick(t,10,[0]*4,0,0)
        self.assertEqual(frame["tc"],"active")
        frame = tick(.7,12,[-.3,0,0,0],0,1)
        self.assertEqual(frame["tc"],"ready")
        self.assertEqual(frame["abs"],"active")
        self.assertEqual(frame["peakSlip"],[-.3,-.1,.2,.4])
        self.assertTrue(frame["tcUsed"])
        self.assertTrue(frame["absUsed"])
        self.assertFalse(tick(2,0,[0]*4,0,0)["tcUsed"])

    def test_long_sprints_time_chassis_thresholds_and_require_a_valid_start(self):
        for start in (0,61,83):
            run = bench.Run()
            for i in range(220):
                time = i/10
                run.feed(sample(time,start+9.3*time,(start*time+4.65*time*time)/3.6))
            data = run.readout()
            if start == 0:
                self.assertAlmostEqual(data["zeroTo200"],200/9.3)
            else:
                self.assertIsNone(data["zeroTo200"])
            if start < 80:
                self.assertAlmostEqual(data["eightyTo160"],80/9.3)
            else:
                self.assertIsNone(data["eightyTo160"])

    def test_initial_physics_settling_does_not_hide_stationary_wheel_values(self):
        run = bench.Run()
        for row in [sample(-.2,.15,0),sample(-.1,.13,0),*drive().splitlines()]:
            run.feed(row)
        self.assertEqual(len(run.wheels),4)
        self.assertAlmostEqual(run.zero,5)

    def test_wheels_at_first_100_are_separate_from_rest_and_following_frames(self):
        run = bench.Run()
        self.assertEqual(run.readout()["liveWheels"], [])
        for line in drive().splitlines():
            fields = line.split()
            if float(fields[1]) == 100 and float(fields[5]) == 0:
                fields[10:14] = [b"3020", b"-2.3", b"0.3", b"0.046"]
            run.feed(b" ".join(fields))
            if float(fields[1]) == 100 and float(fields[5]) == 0:
                self.assertEqual(run.readout()["liveWheels"][0]["camber"], -2.3)
        data = run.readout()
        self.assertEqual(data["wheels"][0]["load"], 3200)
        self.assertEqual(data["wheelsAt100"][0], dict(load=3020,camber=-2.3,toe=.3,travel=46))

    def test_native_samples_produce_times_wheel_values_and_measured_distance(self):
        run = bench.Run()
        for row in drive().splitlines():
            run.feed(row)
        data = run.readout()
        self.assertAlmostEqual(data["zeroTo100"], 5, delta=.01)
        self.assertAlmostEqual(data["fortyTo80"], 2)
        self.assertAlmostEqual(data["brake80"], 33.61*(80/110)**2, delta=.01)
        self.assertEqual(data["wheels"][3], dict(load=3203, camber=-1, toe=.2, travel=43))
        self.assertEqual(data["topSpeed"], 110)
        self.assertEqual(data["rpm"], 3210)
        self.assertEqual(data["gear"], 3)
        self.assertEqual(data["trace"][-1]["speed"], 0)
        self.assertEqual(data["trace"][-1]["spin"], [0,1,2,3])
        self.assertEqual(data["trace"][-1]["poweredSpeed"], 2)
        self.assertEqual(data["trace"][-1]["gear"], 3)
        self.assertAlmostEqual(data["trace"][-1]["time"], 7.7)

    def test_do_not_count_coasting_or_a_teleport_as_braking(self):
        for brake, jump, x in [(0,0,45), (1,1,45), (1,0,1234)]:
            run = bench.Run()
            for row in [sample(0, 81, 0, brake),sample(.1, 79, 2, brake)]:
                run.feed(row)
            for i in range(1,21):
                run.feed(sample(.1+i/10, 79*(1-i/20), 2+43*(1-(1-i/20)**2) if i<20 else x, brake, jump))
            self.assertIsNone(run.readout()["brake80"])

    def test_interpolate_thresholds_and_bound_the_trace_even_on_long_drives(self):
        run = bench.Run()
        run.feed(sample(0,0,0))
        for i in range(1,2001):
            t = i*.02
            run.feed(sample(t, t*3.1, 1.55*t*t/3.6))
        data = run.readout()
        self.assertAlmostEqual(data["fortyTo80"], 40/3.1, places=3)
        self.assertLessEqual(len(data["trace"]), 300)
        self.assertLessEqual(data["trace"][0]["speed"], .1)
        self.assertEqual(data["trace"][-1]["speed"], 124)

    def test_live_trace_keeps_time_and_last_measured_values_between_decimated_frames(self):
        run = bench.Run()
        run.feed(sample(2, 0, 0))
        run.feed(sample(2.02, 1, .003))
        last = run.readout()["trace"][-1]
        self.assertAlmostEqual(last["time"], .02)
        self.assertEqual(last["gear"], 3)
        self.assertEqual(last["speed"], 1)

    def test_completed_run_survives_return_to_pits_and_subsequent_idle_telemetry(self):
        run = bench.Run()
        for row in drive().splitlines():
            run.feed(row)
        data = run.readout()
        run.feed(sample(10, 0, 0, jump=1))
        run.feed(sample(10.02, 0, 0))
        self.assertEqual(run.readout()["trace"], data["trace"])
        self.assertEqual(run.readout()["brake80"], data["brake80"])

    def test_bad_rows_and_sampling_gaps_do_not_join_two_acceleration_segments(self):
        for invalid in [b"invalid", sample(3.55, float("nan"), 16), None]:
            run = bench.Run()
            for row in drive().splitlines()[:36]:
                run.feed(row)
            if invalid:
                run.feed(invalid)
            for i in range(26,52):
                run.feed(sample(1+i/10+(0 if invalid else 1), i*2, i*i/36))
            self.assertIsNone(run.readout()["zeroTo100"])
            self.assertIsNone(run.readout()["fortyTo80"])


class Practice(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.model = self.ac/"content/cars/stock"
        (self.model/"skins/base").mkdir(parents=True)
        (self.model/"ui").mkdir()
        (self.model/"ui/ui_car.json").write_text('{"name":"Stock"}')
        self.race = self.ac/"race.ini"
        self.original = b"[RACE]\nMODEL=stock\n[WIND]\nSPEED_KMH_MAX=51\n[CAR_0]\nSETUP=previous.ini\n"
        self.race.write_bytes(self.original)
        for obj, name, value in ((server.settings, "ac_path", str(self.ac)), (server.settings, "load", server.settings.DEFAULTS),
                                  (server.system, "running", False), (server.system, "ensure_steam", True),
                                  (server.csp, "busy", False), (server, "race_ini", str(self.race)),
                                  (server.kunostracks, "play_options", dict(sessions=["practice"],kind="route")),
                                  (server.multiplayer, "watch", None), (server.weather,"install_controller",None)):
            self.enterContext(mock.patch.object(obj, name, return_value=value))
        self.csp = self.enterContext(mock.patch.object(server.csp, "inspect", return_value={"enabled": True}))
        self.launch = self.enterContext(mock.patch.object(server.system, "start_ac"))
        self.enterContext(mock.patch.object(bench, "_current", None))

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT optional")
    def test_car_physics_records_without_graphics_and_preserves_existing_controller(self):
        data = {"car.ini": b"[HEADER]\nVERSION=extended-1\n", "tyres.ini": b"[HEADER]\nVERSION=10\n",
                "script.lua": b"previousCalls=0\nfunction script.update(dt) previousCalls=previousCalls+1 end"}
        garage._bench_driver(data)
        script = self.ac/"script.lua"
        script.write_bytes(data["script.lua"])
        for scenario in ("success","overflow","wrong","reverse","guide"):
            with self.subTest(scenario=scenario):
                subprocess.run(["luajit",str(Path(__file__).with_name("garage_bench_physics.lua")),
                                str(script),scenario],check=True)

    def test_headless_slot_zero_has_actual_selected_tyre_pair_and_thermal_curves(self):
        data = {"car.ini": b"[HEADER]\nVERSION=1\n", "tyres.ini": b"[COMPOUND_DEFAULT]\nINDEX=2\n"}
        for label, suffix in (("Street",""),("Hard","_1"),("Medium","_2")):
            for axle in ("FRONT","REAR","THERMAL_FRONT","THERMAL_REAR"):
                data["tyres.ini"] += f"[{axle}{suffix}]\nNAME={axle}{label}\n".encode()
        garage._bench_driver(data)
        tyres = garagephysics.ini(data,"tyres")
        self.assertEqual(tyres.getint("COMPOUND_DEFAULT","INDEX"),0)
        for axle in ("FRONT","REAR","THERMAL_FRONT","THERMAL_REAR"):
            self.assertEqual(tyres[axle]["NAME"],axle+"Medium")
            self.assertNotIn(axle+"_1",tyres)
            self.assertNotIn(axle+"_2",tyres)

    def test_failed_headless_launch_leaves_no_display_override_and_preserves_user_edits(self):
        root, draft = self.draft()
        car = root/"data/car.ini"
        car.write_text("[HEADER]\nVERSION=2\n"+car.read_text())
        self.csp.return_value.update(version="0.2.11",build=3465,status="installed")
        general = self.race.parent/"extension/general.ini"
        self.launch.side_effect = OSError("test")
        code, _ = server.start_bench(dict(model=root.name,build=draft))
        self.assertEqual(code,409)
        self.assertFalse(general.exists())
        self.assertEqual(self.race.read_bytes(), self.original)
        self.launch.side_effect = None
        code, result = server.start_bench(dict(model=root.name,build=draft))
        self.assertEqual(code,200,result)
        with general.open("ab") as out:
            out.write(b"[OTHER]\nUSER=123\n")
        bench.cancel(result["token"])
        multiplayer.restore(self.race)
        self.assertEqual(general.read_bytes(),b"[OTHER]\nUSER=123\n")
        self.assertEqual(bench.result(result["token"])["phase"], "cancelled")

    def test_headless_auto_uses_isolated_physics_and_restores_csp_after_exit(self):
        root, draft = self.draft()
        car = root/"data/car.ini"
        car.write_text("[HEADER]\nVERSION=2\n"+car.read_text())
        self.csp.return_value.update(version="0.2.11",build=3465,status="installed")
        saved = garage.install(self.ac, draft)
        general = self.race.parent/"extension/general.ini"
        general.parent.mkdir()
        original = b"; driver configuration\r\n[OTHER]\r\nVALUE=1\r\n"
        for model, build in ((root.name,None),(saved["id"],None),(root.name,draft)):
            with self.subTest(model=model,draft=bool(build)):
                general.write_bytes(original)
                before = garage.read_data(root.parent/model)
                body = dict(model=model,skin="red")
                if build:
                    body["build"] = build
                code, result = server.start_bench(body)
                self.assertEqual(code,200,result)
                try:
                    ini = configparser.ConfigParser()
                    ini.read(self.race)
                    self.assertIn(b"[HEADLESS_MODE]",general.read_bytes())
                    self.assertEqual(ini["RACE"]["__MAP2LAP_HEADLESS"], "1")
                    self.assertTrue((self.ac/"plugins/map2lap.dll").is_file())
                    copy = root.parent/ini["RACE"]["MODEL"]
                    self.assertTrue(garage.BENCH_ID.fullmatch(copy.name))
                    self.assertIn(b"ac.accessCarPhysics()",garage.read_data(copy)["script.lua"])
                    self.assertEqual(garage.read_data(root.parent/model),before)
                    self.assertEqual(result["model"],model)
                    trace = self.ac/bench.APP/(result["token"]+".drive")
                    frames = b"".join(struct.pack("<43f",*map(float,r.split())) for r in drive().splitlines())
                    trace.write_bytes(frames[:-2])
                    self.assertIsNone(bench.result(result["token"])["brake80"])
                    with trace.open("ab") as out:
                        out.write(frames[-2:])
                    with trace.open("ab") as out:
                        out.write(struct.pack("<43f",*map(float,sample(8.71,.12,118,1).split())))
                    trace.with_suffix(".state").write_text("finishing")
                finally:
                    multiplayer.restore(self.race)
                self.assertEqual(bench.result(result["token"])["status"],"ready")
                self.assertEqual(general.read_bytes(),original)
                self.assertFalse(copy.exists())
        code, result = server.start_bench(dict(model=root.name,mode="manual"))
        self.assertEqual(code,200,result)
        self.assertEqual(general.read_bytes(),original)
        multiplayer.restore(self.race)

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT optional")
    def test_telemetry_gap_after_target_preserves_only_completed_measurements(self):
        for test, scenario, status in (("zeroTo100","lateGap","ready"), ("full","lateGap","empty"),
                                       ("brake80","stoppedGap","ready"), ("full","stoppedGap","ready")):
            with self.subTest(test=test, scenario=scenario):
                self.launch.reset_mock()
                result = self.run_app(scenario,test=test)
                self.assertEqual(result["status"],status,result.get("message"))
                if status=="ready":
                    self.assertIsNotNone(result["brake80" if test!="zeroTo100" else test])

    def test_compare_car_list_uses_receipt_revision_and_source(self):
        variant = self.ac/"content/cars/m2l_paint_test"
        (variant/"skins/base").mkdir(parents=True)
        raw = json.dumps({"recipe":{"source":"stock"}}).encode()
        (variant/"map2lap_garage.json").write_bytes(raw)
        saved = next(car for car in server.cars() if car["edited"])
        self.assertEqual(saved["source"], "stock")
        self.assertEqual(saved["revision"], hashlib.sha256(raw).hexdigest())

    def draft(self):
        root = make_e30(self.ac)
        return root, dict(model=root.name, skin="red", front="club", rear="stock", final="short", exportMode="physics")

    def test_draft_runs_real_export_without_saving_or_polling_and_detached_cleanup_removes_it(self):
        root, draft = self.draft()
        saved = garage.install(self.ac, draft)
        before = server.cars()
        files = {f:f.read_bytes() for f in root.parent.rglob("*") if f.is_file()}
        code, result = server.start_bench(dict(model=root.name,skin="red",build=draft))
        self.assertEqual(code, 200, result)
        ini = configparser.ConfigParser()
        ini.read(self.race)
        copy = root.parent/ini["RACE"]["MODEL"]
        self.assertNotIn(copy.name, [root.name, saved["id"]])
        self.assertEqual(result["model"], root.name)
        self.assertEqual(server.cars(), before)
        self.assertEqual(garage.read_data(copy),garage.read_data(root.parent/saved["id"]))
        self.assertTrue((copy/"sfx"/(copy.name+".bank")).is_file())
        self.assertEqual(garage.build_titles(root.parent), {saved["id"]:saved["name"]})
        # As in multiplayer_cleanup.py, use a fresh process without a server or a polling page.
        subprocess.run([sys.executable, "-B", "-c",
                        "from pathlib import Path; from app import multiplayer; import sys; multiplayer.restore(Path(sys.argv[1]))",
                        str(self.race)],cwd=Path(server.__file__).parent,check=True)
        self.assertEqual({f:f.read_bytes() for f in root.parent.rglob("*") if f.is_file()},files)
        self.assertFalse(copy.exists())
        self.assertEqual(self.race.read_bytes(), self.original)

    def test_fully_reset_draft_from_other_model_keeps_original_physics_and_selected_id(self):
        root, draft = self.draft()
        renamed = root.rename(root.parent/"another_car")
        (renamed/"sfx"/(root.name+".bank")).rename(renamed/"sfx"/(renamed.name+".bank"))
        guids = renamed/"sfx/GUIDs.txt"
        guids.write_text(guids.read_text().replace(root.name,renamed.name))
        draft.update(model=renamed.name,front="stock",rear="stock",final="stock")
        code, result = server.start_bench(dict(model=renamed.name,build=draft))
        self.assertEqual(code, 200, result)
        self.assertEqual(result["model"],renamed.name)
        self.assertEqual(bench.result(result["token"])["model"],renamed.name)
        ini = configparser.ConfigParser()
        ini.read(self.race)
        copy = renamed.parent/ini["RACE"]["MODEL"]
        self.assertNotEqual(copy,renamed)
        self.assertEqual(garage.read_data(copy),garage.read_data(renamed))
        multiplayer.restore(self.race)
        self.assertFalse(copy.exists())

    def test_packed_draft_uses_final_session_id_and_only_hides_our_car(self):
        import acd
        root, draft = self.draft()
        foreign = root.parent/"m2l_bench_0123456789abcdef"
        (foreign/"skins/green").mkdir(parents=True)
        (foreign/"map2lap_garage.json").write_text("[]")
        stock = garage.read_data(root)
        acd.write_file(stock, root/"data.acd")
        shutil.rmtree(root/"data")
        before = (root/"data.acd").read_bytes()
        code, result = server.start_bench(dict(model=root.name,build=draft))
        self.assertEqual(code, 200, result)
        ini = configparser.ConfigParser()
        ini.read(self.race)
        copy = root.parent/ini["RACE"]["MODEL"]
        installed = {car["id"] for car in server.cars()}
        self.assertIn(foreign.name, installed)
        self.assertNotIn(copy.name, installed)
        self.assertEqual(acd.read_file(copy/"data.acd"), garagephysics.tune(stock,"club","stock","short")[0])
        multiplayer.restore(self.race)
        self.assertFalse(copy.exists())
        self.assertTrue(foreign.exists())
        self.assertEqual((root/"data.acd").read_bytes(), before)

    def test_unsaved_edit_of_a_copy_uses_its_base_skin_and_keeps_saved_and_original_files(self):
        root, draft = self.draft()
        saved = garage.install(self.ac, draft)
        previous = root.parent/saved["id"]
        before = (previous/"map2lap_garage.json").read_bytes()
        change = draft | dict(skin="blue",final="long")
        code, result = server.start_bench(dict(model=saved["id"],skin="blue",build=change))
        self.assertEqual(code, 200, result)
        self.assertEqual(result["model"],saved["id"])
        self.assertEqual(bench.result(result["token"])["model"], saved["id"])
        ini = configparser.ConfigParser()
        ini.read(self.race)
        copy = root.parent/ini["RACE"]["MODEL"]
        self.assertEqual(ini["RACE"]["SKIN"], "blue")
        self.assertEqual(ini["CAR_0"]["SKIN"], "blue")
        self.assertEqual([p.name for p in (copy/"skins").iterdir()],["blue"])
        self.assertEqual(garage.read_data(copy),garagephysics.tune(garage.read_data(root),"club","stock","long")[0])
        multiplayer.restore(self.race)
        self.assertFalse(copy.exists())
        self.assertEqual((previous/"map2lap_garage.json").read_bytes(), before)
        self.assertEqual(garage.install(self.ac, draft),saved)

    def test_visual_draft_keeps_stock_physics_and_cleanup_leaves_foreign_changes_alone(self):
        root, draft = self.draft()
        code, result = server.start_bench(dict(model=root.name,build=draft | {"exportMode":"visual"}))
        self.assertEqual(code, 200, result)
        ini = configparser.ConfigParser()
        ini.read(self.race)
        copy = root.parent/ini["RACE"]["MODEL"]
        self.assertNotEqual(copy,root)
        self.assertEqual(garage.read_data(copy),garage.read_data(root))
        added = copy/"new.txt"
        added.write_text("external")
        multiplayer.restore(self.race)
        self.assertEqual(added.read_text(),"external")
        self.assertEqual(self.race.read_bytes(), self.original)

    def test_draft_never_publishes_a_save_or_falls_back_to_an_unrelated_car(self):
        root, draft = self.draft()
        for bad in (draft | {"replace":root.name}, draft | {"saveAs":True},
                    draft | {"model":"stock"}, draft | {"exportMode":"bad"},None):
            code, _ = server.start_bench(dict(model=root.name, build=bad))
            self.assertIn(code,(400,409))
        self.launch.assert_not_called()
        self.assertEqual(self.race.read_bytes(), self.original)
        self.assertEqual(set(p.name for p in root.parent.iterdir()),{root.name,"stock"})

    def test_draft_removed_on_errors_before_and_after_the_temporary_session_is_armed(self):
        root, draft = self.draft()
        for failure in [mock.patch.object(bench.Session,"install",side_effect=OSError("cannot install Lua app")),
                        mock.patch.object(server.system,"start_ac",side_effect=OSError("cannot launch"))]:
            with failure:
                code, _ = server.start_bench(dict(model=root.name, build=draft))
            self.assertEqual(code,409)
            self.assertEqual(self.race.read_bytes(), self.original)
            self.assertEqual(set(p.name for p in root.parent.iterdir()),{root.name,"stock"})

    def start(self, **choices):
        code, result = server.start_bench(dict(model="stock", **choices))
        self.assertEqual(code, 200, result)
        self.launch.assert_called_once()
        token = result["token"]
        self.folder = self.ac/bench.APP
        self.trace = self.folder/(token+".drive")
        return token

    def test_dry_still_practice_reports_live_samples_then_finishes_after_session_cleanup(self):
        token = self.start()
        ini = configparser.ConfigParser()
        ini.read(self.race)
        self.assertEqual(ini["RACE"]["__MAP2LAP_BENCH"], token)
        self.assertEqual(ini["RACE"]["__MAP2LAP_BENCH_MODE"], "auto")
        self.assertEqual(ini["RACE"]["__MAP2LAP_BENCH_TEST"], "full")
        self.assertEqual(ini["RACE"]["TRACK"], "ks_drag")
        self.assertEqual(ini["RACE"]["CONFIG_TRACK"], "drag2000")
        self.assertEqual(ini["CAR_0"]["SETUP"], "")
        self.assertEqual(ini["SESSION_0"]["TYPE"], "1")
        self.assertEqual(ini["WEATHER"]["NAME"], "3_clear")
        self.assertEqual(ini["DYNAMIC_TRACK"]["SESSION_START"], "100")
        self.assertEqual([ini["WIND"]["SPEED_KMH_"+key] for key in ("MAX","MIN")], ["0","0"])
        self.assertEqual(bench.result(token)["status"], "starting")
        self.trace.with_suffix(".state").write_text("accelerating")
        self.trace.write_bytes(drive()[:-8])
        self.assertEqual(bench.result(token)["phase"], "accelerating")
        self.assertEqual(bench.result(token)["status"], "driving")
        self.assertIsNone(bench.result(token)["brake80"])
        with self.trace.open("ab") as out:
            out.write(drive()[-8:])
        self.trace.with_suffix(".state").write_text("finishing")
        multiplayer.restore(self.race)
        self.assertEqual(self.race.read_bytes(), self.original)
        data = bench.result(token)
        self.assertEqual((data["status"],data["model"]), ("ready","stock"))
        self.assertIsNotNone(data["brake80"])
        self.assertFalse(self.trace.exists())
        self.assertEqual(bench.result(token), data)
        with self.assertRaises(ValueError):
            bench.result("another session")

    def test_disabled_csp_or_foreign_helper_cannot_launch(self):
        self.csp.return_value = {"enabled":False}
        self.assertEqual(server.start_bench(dict(model="stock"))[0], 409)
        self.csp.return_value = {"enabled":True}
        folder = self.ac/bench.APP
        folder.mkdir(parents=True)
        (folder/"manifest.ini").write_text("AUTHOR=other")
        self.assertEqual(server.start_bench(dict(model="stock"))[0], 409)
        self.launch.assert_not_called()

    def test_missing_layout_explains_which_installation_the_driver_needs(self):
        server.kunostracks.play_options.return_value = None
        code, result = server.start_bench(dict(model="stock"))
        self.assertEqual(code, 404)
        self.assertIn("Drag 2000m", result["error"])
        self.launch.assert_not_called()

    def test_drive_with_no_physics_data_ends_empty(self):
        token = self.start()
        multiplayer.restore(self.race)
        self.assertEqual(bench.result(token)["status"], "empty")

    def test_failed_launch_restores_settings_and_disarms_the_app(self):
        self.launch.side_effect = OSError("Cannot start")
        self.assertEqual(server.start_bench(dict(model="stock"))[0], 409)
        self.assertEqual(self.race.read_bytes(), self.original)
        self.assertFalse((self.ac/bench.APP/"armed").exists())

    def test_bench_get_and_post_share_a_token_and_reject_a_foreign_host(self):
        def request(method, query="", host="localhost:8800", payload=None):
            handler = object.__new__(server.Handler)
            handler.command, handler.path = method, "/api/garage/bench"+query
            data = json.dumps(payload or {"model":"stock"}).encode()
            handler.headers = {"Content-Length":str(len(data)), "Content-Type":"application/json", "Host":host}
            handler.rfile = BytesIO(data)
            handler._send = mock.Mock()
            getattr(handler, "do_"+method)()
            return handler._send.call_args.args
        self.assertEqual(request("POST", host="bad.invalid")[0], 403)
        code, result = request("POST")
        self.assertEqual(code, 200)
        query = "?token="+result["token"]
        self.assertEqual(request("GET", query, "bad.invalid")[0], 403)
        self.assertEqual(request("GET", "?token=bad")[0], 404)
        self.assertEqual(request("GET", query)[1]["status"], "starting")
        self.assertEqual(request("POST", "/cancel", payload={"token":"bad"})[0], 404)
        self.assertEqual(request("POST", "/cancel", payload={"token":result["token"]}), (200, {"ok":True}))
        multiplayer.restore(self.race)
        self.assertEqual(request("GET", query)[1]["status"], "empty")
        code, result = request("POST", "/start", payload={"model":"stock","mode":"manual","test":"brake80"})
        self.assertEqual(code, 200)
        data = request("GET", "?token="+result["token"])[1]
        self.assertEqual((data["mode"], data["test"]), ("manual","brake80"))
        ini = configparser.ConfigParser()
        ini.read(self.race)
        self.assertEqual(ini["RACE"]["__MAP2LAP_BENCH_MODE"], "manual")
        self.assertEqual(ini["RACE"]["__MAP2LAP_BENCH_TEST"], "brake80")
        multiplayer.restore(self.race)

    def test_bad_mode_or_test_cannot_accidentally_enable_automatic_driving(self):
        for choice in (dict(mode="Manual"),dict(mode=""),dict(test=42),dict(test="other")):
            self.assertEqual(server.start_bench(dict(model="stock", **choice))[0], 400)
        self.launch.assert_not_called()

    def test_partial_run_cannot_replace_the_last_completed_result(self):
        token = self.start()
        self.trace.write_bytes(drive().rsplit(b"\n", 12)[0] + b"\n")
        multiplayer.restore(self.race)
        result = bench.result(token)
        self.assertEqual(result["status"], "empty")
        self.assertEqual(result["phase"], "failed")
        self.assertIn("incomplete", result["message"].lower())

    def test_cancel_is_owned_by_this_launch_only(self):
        token = self.start()
        with self.assertRaises(ValueError):
            bench.cancel("bad")
        flag = self.trace.with_suffix(".cancel")
        self.assertFalse(flag.exists())
        self.assertEqual(bench.cancel(token), {"ok":True})
        self.assertTrue(flag.exists())
        self.assertEqual(bench.result(token)["phase"], "cancelled")
        multiplayer.restore(self.race)
        self.assertEqual(bench.result(token)["status"], "empty")
        self.assertFalse(flag.exists())

    def run_app(self, scenario, mode="auto", test="full"):
        token = self.start(mode=mode,test=test)
        if scenario=="cancel":
            bench.cancel(token)
        try:
            subprocess.run(["luajit",str(Path(__file__).with_name("garage_bench.lua")),
                            str(self.folder),token,scenario,mode,test],check=True)
        finally:
            multiplayer.restore(self.race)
        return bench.result(token)

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT optional")
    def test_real_csp_app_drives_shifts_brakes_closes_and_disarms(self):
        result = self.run_app("success")
        self.assertEqual(result["status"], "ready", result.get("message"))
        self.assertEqual(result["wheels"][2], dict(load=872,camber=-2,toe=.1,travel=10))
        self.assertEqual(result["spin"],[0,1,2,3])
        self.assertEqual(result["tyreCoreC"],[65,66,67,68])
        self.assertEqual(result["longitudinalG"],-.7)
        self.assertIsNone(result["boostBar"])
        self.assertIsNone(result["clutchSlipRpm"])
        self.assertIn(0, {frame["gear"] for frame in result["trace"] if 32 < frame["speed"] < 39})
        self.assertAlmostEqual(result["zeroTo100"], 4)
        self.assertAlmostEqual(result["brake80"], 80/3.6*.8)

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT optional")
    def test_manual_never_overrides_inputs_and_auto_stops_after_each_selected_target(self):
        for mode in ("manual","auto"):
            for test, target in (("full",100),("brake80",90),("fortyTo80",80),("zeroTo100",100),
                                 ("zeroTo200",200),("eightyTo160",160)):
                with self.subTest(mode=mode, test=test):
                    self.launch.reset_mock()
                    result = self.run_app("success",mode,test)
                    self.assertEqual(result["status"], "ready", result.get("message"))
                    self.assertEqual(result["topSpeed"],target)
                    self.assertEqual((result["mode"],result["test"]), (mode,test))
                    self.assertIsNotNone(result["fortyTo80"])
                    if test in ("full","brake80"):
                        self.assertIsNotNone(result["brake80"])
                    else:
                        self.assertIsNotNone(result[test])
                    self.assertEqual(result["speed"],target if mode=="manual" and test not in ("full","brake80") else 0)

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT optional")
    def test_fast_auto_run_can_use_the_stopping_reserve_but_cannot_accelerate_into_it(self):
        result = self.run_app("reserve","auto","zeroTo200")
        self.assertEqual(result["status"],"ready",result.get("message"))
        self.assertEqual(result["speed"],0)
        self.launch.reset_mock()
        result = self.run_app("tooSlow","auto","zeroTo200")
        self.assertEqual(result["status"],"empty")
        self.assertIn("200 km/h",result["message"])

    def test_shorter_pass_cannot_complete_a_longer_sprint(self):
        for test in ("zeroTo200","eightyTo160"):
            self.launch.reset_mock()
            token = self.start(test=test)
            self.trace.write_bytes(drive())
            self.trace.with_suffix(".state").write_text("finishing")
            multiplayer.restore(self.race)
            self.assertEqual(bench.result(token)["status"],"empty")

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT optional")
    def test_instability_reports_the_specific_measured_limit(self):
        for scenario, reason in (("yaw","5°/s"),("unstable","2.00 m"),("collision","contact"),
                                 ("heading","4.0°"),("justOver","exceeded 3°"),("spin","18.0°/s")):
            with self.subTest(scenario=scenario):
                self.launch.reset_mock()
                result = self.run_app(scenario)
                self.assertEqual(result["status"],"empty")
                self.assertIn(reason,result["message"])

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT optional")
    def test_real_csp_app_fails_closed_when_controls_unavailable_or_inactive(self):
        for scenario in ("unsupported", "inactive", "unstable", "pause", "cancel", "slip", "stale", "yaw"):
            with self.subTest(scenario=scenario):
                self.launch.reset_mock()
                result = self.run_app(scenario)
                self.assertEqual(result["status"], "empty")
                self.assertEqual(result["phase"], "cancelled" if scenario in ("pause","cancel","slip") else "failed")
                self.assertTrue(result["message"])


if __name__ == "__main__":
    unittest.main()
