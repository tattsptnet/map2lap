"""Kunos' acServer for a lobby: its config per phase, the track data it needs, and the process."""
import configparser
import json
import os
from pathlib import Path
import http.server
import shutil
import socket
import subprocess
import sys
import threading
import tempfile
import time
import unittest
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from app import acserver  # noqa: E402

SETUP = {"track": "m2l_circuit", "car": "bmw_m3_e30", "slots": 6, "laps": 3, "sun_angle": -20, "ambient": 18,
         "road": 25, "graphics": "3_clear"}
PORTS = {"tcp": 9600, "udp": 9600, "http": 8081}


def ini(text):
    parser = configparser.ConfigParser(strict=True)
    parser.optionxform = str
    parser.read_string(text)
    return parser


class Config(unittest.TestCase):
    def test_every_phase_names_the_server_settings(self):
        for phase in ("waiting", "race", "free"):
            with self.subTest(phase):
                text = acserver.server_cfg(phase, SETUP, "s3cret-pass", PORTS, admin_password="adm1n-pass")
                cfg = ini(text)
                server = cfg["SERVER"]
                self.assertEqual((server["TRACK"], server["CARS"], server["CONFIG_TRACK"]), ("m2l_circuit", "bmw_m3_e30", ""))
                self.assertEqual((server["REGISTER_TO_LOBBY"], server["MAX_CLIENTS"], server["LOOP_MODE"]), ("0", "6", "1"))
                self.assertEqual((server["PASSWORD"], server["ADMIN_PASSWORD"]), ("s3cret-pass", "adm1n-pass"))
                self.assertEqual((server["TCP_PORT"], server["UDP_PORT"], server["HTTP_PORT"]), ("9600", "9600", "8081"))
                self.assertEqual(server["SUN_ANGLE"], "-20")
                self.assertEqual(cfg["WEATHER_0"]["GRAPHICS"], "3_clear")
                self.assertEqual(cfg["WEATHER_0"]["BASE_TEMPERATURE_AMBIENT"], "18")
                # acServer adds BASE_TEMPERATURE_ROAD to the air's (tested: air 20, ROAD=26 gave a 46 °C road)
                self.assertEqual(cfg["WEATHER_0"]["BASE_TEMPERATURE_ROAD"], "7")
                self.assertNotRegex(text, r"(?m)^TIME=0$")

    def test_temperatures_below_zero_reach_ac_as_zero(self):
        # acServer sends whole degrees unsigned: air -5 and road -2 reached AC as 251 and 254 °C (2026-12-10)
        for air, road, sent in [(-5, -2, ("0", "0")), (-5, 3, ("0", "3")), (2, -1, ("2", "-2"))]:
            with self.subTest(air=air, road=road):
                weather = ini(acserver.server_cfg("waiting", {**SETUP, "ambient": air, "road": road}, "pw", PORTS))["WEATHER_0"]
                self.assertEqual((weather["BASE_TEMPERATURE_AMBIENT"], weather["BASE_TEMPERATURE_ROAD"]), sent)

    def test_waiting_and_free_are_a_day_long_practice(self):
        for phase in ("waiting", "free"):
            cfg = ini(acserver.server_cfg(phase, SETUP, "s3cret-pass", PORTS))
            self.assertEqual([s for s in cfg.sections() if s in ("PRACTICE", "QUALIFY", "RACE")], ["PRACTICE"])
            self.assertEqual((cfg["PRACTICE"]["TIME"], cfg["PRACTICE"]["IS_OPEN"]), ("1440", "1"))

    def test_race_is_one_race_with_a_45_second_wait(self):
        cfg = ini(acserver.server_cfg("race", SETUP, "s3cret-pass", PORTS))
        self.assertEqual([s for s in cfg.sections() if s in ("PRACTICE", "QUALIFY", "RACE")], ["RACE"])
        self.assertEqual((cfg["RACE"]["LAPS"], cfg["RACE"]["WAIT_TIME"], cfg["RACE"]["IS_OPEN"]), ("3", "45", "1"))
        route = ini(acserver.server_cfg("race", {**SETUP, "laps": None}, "s3cret-pass", PORTS))
        self.assertEqual(route["RACE"]["LAPS"], "1")

    def test_an_unknown_phase_is_refused(self):
        with self.assertRaises(ValueError):
            acserver.server_cfg("qualify", SETUP, "s3cret-pass", PORTS)

    def test_entry_list_has_a_car_per_slot(self):
        cfg = ini(acserver.entry_list("bmw_m3_e30", 6))
        self.assertEqual(cfg.sections(), [f"CAR_{i}" for i in range(6)])
        self.assertEqual({cfg[s]["MODEL"] for s in cfg.sections()}, {"bmw_m3_e30"})
        self.assertEqual(cfg["CAR_5"]["SPECTATOR_MODE"], "0")


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_install_track_data_copies_only_surfaces_ini(self):
        track = self.root / "ac" / "content" / "tracks" / "m2l_circuit"
        (track / "data").mkdir(parents=True)
        (track / "data" / "surfaces.ini").write_text("[SURFACE_0]\nKEY=ROAD\n")
        (track / "data" / "map2lap.json").write_text("{}")
        (track / "m2l_circuit.kn5").write_bytes(b"sc6969")
        acserver.install_track_data(self.root / "ac", track)
        target = self.root / "ac" / "server" / "content" / "tracks" / "m2l_circuit"
        self.assertEqual(sorted(p.relative_to(target).as_posix() for p in target.rglob("*")), ["data", "data/surfaces.ini"])
        self.assertEqual((target / "data" / "surfaces.ini").read_text(), "[SURFACE_0]\nKEY=ROAD\n")

    def test_race_over_is_a_results_file_newer_than_the_start(self):
        results = self.root / "ac" / "server" / "results"
        results.mkdir(parents=True)
        server = acserver.Server(self.root / "ac", self.root / "work")
        old = results / "2026_12_9_10_0_RACE.json"
        old.write_text("{}")
        os.utime(old, (1000, 1000))
        self.assertFalse(server.race_over(2000))
        new = results / "2026_12_9_11_0_RACE.json"
        new.write_text("{}")
        os.utime(new, (3000, 3000))
        self.assertTrue(server.race_over(2000))
        self.assertFalse(server.race_over(4000))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Ports(unittest.TestCase):
    def test_free_ports_are_not_busy(self):
        port = free_port()
        self.assertEqual(acserver.busy_ports({"tcp": port, "udp": port, "http": free_port()}), [])

    def test_ports_another_program_listens_on_are_named(self):
        tcp, udp = socket.socket(), socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        with tcp, udp:
            tcp.bind(("127.0.0.1", 0))      # (as a container publishing on 127.0.0.1 does)
            tcp.listen()
            udp.bind(("127.0.0.1", 0))
            http_port = tcp.getsockname()[1]
            udp_port = udp.getsockname()[1]
            busy = acserver.busy_ports({"tcp": free_port(), "udp": udp_port, "http": http_port})
        self.assertEqual(busy, [f"UDP {udp_port}", f"TCP {http_port}"])


class Ready(unittest.TestCase):
    """Server.ready: the process runs and its HTTP port answers /INFO."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = acserver.Server(Path(self.tmp.name), Path(self.tmp.name) / "work")

    def tearDown(self):
        self.server.stop()
        self.tmp.cleanup()

    def test_a_running_server_that_answers_info_is_ready(self):
        class Info(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200 if self.path == "/INFO" else 404)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *args):
                pass
        httpd = http.server.HTTPServer(("127.0.0.1", 0), Info)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.server.proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            self.assertTrue(self.server.ready({"http": httpd.server_address[1]}, timeout=5))
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_a_server_that_ended_is_not_ready_without_waiting_out_the_timeout(self):
        self.server.proc = subprocess.Popen([sys.executable, "-c", "pass"])
        started = time.monotonic()
        self.assertFalse(self.server.ready({"http": free_port()}, timeout=20))
        self.assertLess(time.monotonic() - started, 5)


@unittest.skipIf(os.name == "nt", "the parent-death signal is Linux's")
class Process(unittest.TestCase):
    """acServer runs until stopped or Map2Lap ends, whichever thread started it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        ac = Path(self.tmp.name)
        exe = ac / "server" / "acServer"
        exe.parent.mkdir()
        exe.write_text("#!/bin/sh\nexec sleep 30\n")
        exe.chmod(0o755)
        self.server = acserver.Server(ac, ac / "work")

    def tearDown(self):
        self.server.stop()
        self.tmp.cleanup()

    def test_acserver_outlives_the_thread_that_started_it(self):
        # (a page request's thread starts it and ends right after; the old parent-death signal then ended acServer)
        starter = threading.Thread(target=self.server.start, args=("waiting", SETUP, "s3cret-pass", PORTS))
        starter.start()
        starter.join()
        time.sleep(0.5)
        self.assertTrue(self.server.running(), f"acServer ended with {self.server.proc.poll()}")


@unittest.skipUnless(os.environ.get("MAP2LAP_ACSERVER_AC"), "set MAP2LAP_ACSERVER_AC to an AC folder with server/")
class RealServer(unittest.TestCase):
    """Kunos' acServer from an AC folder, copied first: the AC folder itself is never changed."""

    def test_a_real_acserver_answers_info_with_the_track(self):
        ac = Path(os.environ["MAP2LAP_ACSERVER_AC"])
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "ac"
            shutil.copytree(ac / "server", copy / "server", ignore=shutil.ignore_patterns("results", "logs"))
            track = Path(tmp) / "track" / "m2l_lobbytest"
            (track / "data").mkdir(parents=True)
            shutil.copy(ac / "system" / "data" / "surfaces.ini", track / "data" / "surfaces.ini")
            acserver.install_track_data(copy, track)
            server = acserver.Server(copy, Path(tmp) / "work")
            ports = {"tcp": 9651, "udp": 9651, "http": 8092}
            server.start("waiting", {**SETUP, "track": "m2l_lobbytest", "car": "bmw_m3_e30"}, "s3cret-pass", ports)
            try:
                self.assertTrue(server.ready(ports), (Path(tmp) / "work" / "acserver.log").read_text(errors="replace")[-2000:])
                info = None
                for _ in range(50):
                    try:
                        with urllib.request.urlopen("http://127.0.0.1:8092/INFO", timeout=1) as r:
                            info = json.loads(r.read())
                        break
                    except OSError:
                        time.sleep(.2)
                self.assertIsNotNone(info, (Path(tmp) / "work" / "acserver.log").read_text(errors="replace")[-2000:])
                self.assertEqual((info["track"], info["cars"], info["maxclients"], info["pass"]),
                                 ("m2l_lobbytest", ["bmw_m3_e30"], 6, True))
                self.assertTrue(server.running())
            finally:
                server.stop()
            self.assertFalse(server.running())


if __name__ == "__main__":
    unittest.main()
