"""Product Play ships and starts snow acceleration without requiring a compiler or touching another session."""
from pathlib import Path
import os
import json
import mmap
import math
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from app import csp, system

ROOT = Path(__file__).resolve().parents[2]


class WeatherLaunchTest(unittest.TestCase):
    def launch(self, *, windows=True, present=True, enabled=True, fail=False, weather_effects=True, launcher=False, shuffle=None, live=False):
        with mock.patch.object(system, 'WIN', windows), \
             mock.patch.object(system, 'running', return_value=launcher), \
             mock.patch.object(system, 'proton', return_value='/proton/proton'), \
             mock.patch.object(system, 'runtime', return_value='/runtime'), \
             mock.patch.object(system, 'compatdata', return_value='/steam/compatdata/244210'), \
             mock.patch.object(system, 'steam_roots', return_value=['/steam']), \
             mock.patch.object(system, 'steam_libraries', return_value=['/steam']), \
             mock.patch.object(csp, 'inspect', return_value={'status': 'installed', 'enabled': enabled}), \
             mock.patch.object(Path, 'is_file', lambda p: live if p.name == 'live.txt' else present), \
             mock.patch.object(system, '_detached', side_effect=[OSError('blocked helper'), mock.Mock()] if fail else None) as start:
            system.start_ac('/games/assettocorsa', weather_effects=weather_effects, shuffle=shuffle)
        return start

    def test_shuffle_starts_one_game_even_without_weather(self):
        folder = Path('/games/assettocorsa/content/tracks/one/extension/map2lap_shuffle')
        for windows in (True, False):
            for snow in (True, False):
                start = self.launch(windows=windows, weather_effects=snow, shuffle=folder)
                cmd = start.call_args.args[0]
                self.assertEqual(start.call_count, 1)
                self.assertEqual(Path(cmd[0 if windows else 5]).name, 'music-worker.exe')
                self.assertEqual(sum(arg.endswith('acs.exe') for arg in cmd), 1)
                self.assertIn(r'content\tracks\one\extension\map2lap_shuffle', cmd)
                self.assertEqual('--weather' in cmd, snow)

    def test_proton_live_limits_large_worker_pools_only_for_this_game(self):
        playlist = Path('/games/assettocorsa/content/tracks/one/extension/map2lap_shuffle')
        key = 'WINE_CPU_TOPOLOGY'
        with mock.patch.dict(os.environ), mock.patch.object(
                os, 'sched_getaffinity', create=True, return_value=set(range(2, 34))) as cpus:
            os.environ.pop(key, None)
            def environment(**kwargs):
                return self.launch(live=True, **kwargs).call_args.kwargs['env']

            self.assertNotIn(key, environment(windows=False))
            self.assertNotIn(key, environment(windows=True, shuffle=playlist))
            offline = self.launch(windows=False, shuffle=playlist)
            self.assertNotIn(key, offline.call_args.kwargs['env'])
            self.assertEqual(environment(windows=False, shuffle=playlist)[key], '8:2,3,4,5,6,7,8,9')
            self.assertNotIn(key, os.environ)
            os.environ[key] = '2:2,3'
            self.assertEqual(environment(windows=False, shuffle=playlist)[key], '2:2,3')
            os.environ.pop(key)
            cpus.return_value = set(range(8))
            self.assertNotIn(key, environment(windows=False, shuffle=playlist))

    def test_windows_starts_shipped_helper_with_the_game_as_its_child(self):
        start = self.launch()
        command = start.call_args.args[0]
        self.assertEqual(Path(command[0]).name, 'weather-worker.exe')
        self.assertEqual(command[1], '--launch-ac')
        self.assertTrue(command[2].endswith('acs.exe'))
        self.assertEqual(start.call_args.kwargs['cwd'], '/games/assettocorsa')

    def test_windows_names_the_game_to_steam_with_and_without_the_helper(self):
        # Without SteamAppId (or a steam_appid.txt only Content Manager writes) Steam restarts acs.exe through the
        # launcher: Play ended in AC's main menu on a Windows PC without Content Manager.
        for options in ({}, {'weather_effects': False}):
            start = self.launch(**options)
            self.assertEqual(start.call_args.kwargs['env']['SteamAppId'], '244210')
            self.assertIn('PATH', start.call_args.kwargs['env'])

    def test_disabling_weather_effects_bypasses_the_helper_on_windows_and_proton(self):
        for windows in (True, False):
            command = self.launch(windows=windows, weather_effects=False).call_args.args[0]
            self.assertFalse(any('weather-worker' in arg for arg in command))
            self.assertTrue(command[-1].endswith('acs.exe'))

    def test_proton_runs_the_windows_helper_in_the_games_prefix_and_runtime(self):
        start = self.launch(windows=False)
        command = start.call_args.args[0]
        self.assertEqual(command[:5], [os.path.join('/runtime', '_v2-entry-point'), '--verb=waitforexitandrun', '--', '/proton/proton', 'waitforexitandrun'])
        self.assertEqual(Path(command[5]).name, 'weather-worker.exe')
        self.assertEqual(command[6:], ['--launch-ac', r'Z:\games\assettocorsa\acs.exe'])
        self.assertEqual(start.call_args.kwargs['env']['STEAM_COMPAT_DATA_PATH'], '/steam/compatdata/244210')
        self.assertIn('dwrite=n,b', start.call_args.kwargs['env']['WINEDLLOVERRIDES'])

    def test_open_launcher_does_not_block_proton_play(self):
        command = self.launch(windows=False, launcher=True).call_args.args[0]
        self.assertEqual(command[4], 'run')
        self.assertEqual(command[1], '--verb=run')

    def test_missing_helper_or_disabled_csp_keeps_direct_play(self):
        for options in ({'present': False}, {'enabled': False}):
            with self.subTest(options=options):
                command = self.launch(**options).call_args.args[0]
                self.assertEqual(len(command), 1)
                self.assertTrue(command[0].endswith('acs.exe'))

    def test_helper_launch_failure_falls_back_to_direct_game_launch(self):
        start = self.launch(fail=True)
        self.assertEqual(start.call_count, 2)
        command = start.call_args.args[0]
        self.assertEqual(len(command), 1)
        self.assertTrue(command[0].endswith('acs.exe'))


@unittest.skipUnless(os.name == 'nt', 'Windows helper lifecycle; Linux uses this executable through Proton')
class WeatherExecutableTest(unittest.TestCase):
    def test_shipped_helper_launches_its_own_child_and_exits_with_it(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            done, log = root / 'done', root / 'worker.log'
            child = "import pathlib,time,sys; end=time.monotonic()+10; p=pathlib.Path(sys.argv[1]);\nwhile not p.exists() and time.monotonic()<end: time.sleep(.02)"
            with log.open('w') as output:
                process = subprocess.Popen([str(ROOT / 'src/bin/weather-worker.exe'), '--channel',
                                            'Local\\Map2Lap.Test.' + uuid.uuid4().hex, '--launch-ac', sys.executable,
                                            '-c', child, str(done)], stdout=output, stderr=subprocess.PIPE,
                                           creationflags=subprocess.CREATE_NO_WINDOW)
                try:
                    deadline = time.monotonic() + 5
                    while not log.read_text().strip() and process.poll() is None and time.monotonic() < deadline:
                        time.sleep(.02)
                    self.assertIsNone(process.poll(), process.stderr.read() if process.poll() is not None else '')
                    receipt = json.loads(log.read_text().splitlines()[0])
                    self.assertTrue(receipt['ready'])
                    self.assertNotEqual(receipt['pid'], receipt['ac_pid'])
                    self.assertEqual(receipt['pid'], process.pid)
                    channel = process.args[2]
                    with mmap.mmap(-1, receipt['bytes'], tagname=channel) as shared:
                        params = [0.] * 20
                        params[8], params[9], params[11], params[13], params[16] = 1, .001, 1, 1, 1
                        struct.pack_into('<20d', shared, 48, *params)
                        struct.pack_into('<7d', shared, 992, 0, 0, 5, .5, 1, 0, 1)
                        struct.pack_into('<I', shared, 24, 1)
                        struct.pack_into('<I', shared, 12, 1)
                        deadline = time.monotonic() + 3
                        while struct.unpack_from('<I', shared, 16)[0] != 1 and time.monotonic() < deadline:
                            time.sleep(.01)
                        self.assertEqual(struct.unpack_from('<I', shared, 16)[0], 1)
                        self.assertEqual(struct.unpack_from('<I', shared, 28)[0], 1)
                        vertices = struct.unpack_from('<16f', shared, 992 + 16383 * 56)
                        self.assertTrue(all(math.isfinite(v) for v in vertices))
                        self.assertGreater(vertices[4], -1)
                        self.assertGreater(vertices[3], 0)
                    done.touch()
                    self.assertEqual(process.wait(timeout=5), 0)
                finally:
                    done.touch()
                    if process.poll() is None:
                        process.terminate()
                    process.communicate(timeout=5)


class WeatherPackageTest(unittest.TestCase):
    def test_both_platform_archives_require_the_compiled_current_helper(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        import make_release
        for platform in ('win', 'linux'):
            files = make_release.files(platform)
            self.assertIn('src/bin/weather-worker.exe', files)
            self.assertIn('src/bin/music-worker.exe', files)
            self.assertIn('src/bin/music-worker-LICENSES.txt', files)
            self.assertNotIn('src/bin/snow-worker.exe', files)
        make_release.check_music_worker()
        make_release.check_weather_worker()
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(make_release, 'HERE', folder):
            with self.assertRaisesRegex(SystemExit, "music"):
                make_release.check_music_worker()
            with self.assertRaisesRegex(SystemExit, "weather"):
                make_release.check_weather_worker()


if __name__ == '__main__':
    unittest.main()
