"""Radio analysis and the open road handed to CSP."""
import io
import json
import os
import shutil
import subprocess
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
from app import multiplayer, musictrack
from track import songlive, songradio, songroute


def music(seconds=10, reverse=False):
    """Pulses in alternating melody bands plus a changing bass. Pure."""
    t = np.arange(48000*seconds)/48000
    tone = np.array([146., 800., 3000., 180., 2400.])
    hz = (tone[::-1] if reverse else tone)[(t//2).astype(int)%len(tone)]
    return ((13000*np.sin(2*np.pi*hz*t)+6500*np.sin(2*np.pi*72*t))*(1-t%.5*1.8)).astype("<i2")


class RadioTest(unittest.TestCase):
    def test_opening_uses_ten_seconds_of_audio_and_the_single_measurement(self):
        blob = io.BytesIO()
        sf.write(blob, music(14), 48000, format="WAV")
        with patch("urllib.request.urlopen", return_value=io.BytesIO(blob.getvalue())):
            notes = musictrack._radio_sample("https://example.test/stream")
        self.assertAlmostEqual(notes["duration"], 10, delta=.06)
        self.assertTrue(notes["beat_times"])
        self.assertTrue(any(hit["source"]=="harmonic" for hit in notes["source_onsets"]))
        self.assertEqual(len(notes["band_energy"]), 3)

    def test_window_overwrites_the_oldest_audio_and_only_produces_complete_batches(self):
        seen = []
        def analyse(pcm):
            seen.append((len(pcm), pcm[0], pcm[-1]))
            return {}
        with patch.object(songradio, "analyse", analyse):
            window = songradio.History()
            for i in range(20):
                block = bytes([i])*960000
                self.assertEqual(list(window.feed(block[:101])), [])
                self.assertEqual(list(window.feed(block[101:])), [{}])
        self.assertEqual(len(seen), 20)
        self.assertEqual(seen[0], (960000,0,0))
        self.assertEqual(seen[-1], (18*960000,2,19))

    def test_banked_strips_change_with_the_recent_music_and_join_on_a_level_tangent(self):
        a,b = (songradio.analyse(music(reverse=reverse).tobytes()) for reverse in (False,True))
        first = songradio.frames(a)
        second = songradio.frames(b)
        self.assertGreater(np.ptp(first["mountain"][:,1]-second["mountain"][:,1]), 20)
        for profile in songroute.PROFILES:
            road = first[profile]
            self.assertEqual(road.shape, (385,10))
            np.testing.assert_allclose(road[:,[0,1,3]], first["mountain"][:,[0,1,3]])
            np.testing.assert_allclose(road[[0,-1],4:], [[6,0,0,0,1,0]]*2, atol=1e-7)
            chord = np.diff(road[:,[1,3]],axis=0)
            np.testing.assert_allclose(np.linalg.norm(chord,axis=1), 2., atol=1e-7)
            self.assertLess(chord[:,1].max(), -.6)
            yaw = np.arctan2(chord[:,0],-chord[:,1])
            self.assertLess(abs(np.diff(yaw)).max(), 2/30)
            self.assertGreater(abs(np.diff(yaw)).max(), 2/100)
            self.assertGreater(np.ptp(road[:,2]), 1)
        self.assertLess(first["downhill"][-1,2], 0.)

    def test_mountain_broadcast_can_climb_sixteen_percent(self):
        energy = [.2]*100
        notes = dict(duration=10, window_dt=.1, energy=energy, band_energy=[energy, [0.]*100, [0.]*100])
        rows = songradio.frames(notes)["mountain"]
        grade = np.diff(rows[:,2])/np.diff(rows[:,0])
        self.assertAlmostEqual(grade.max(), .16)
        self.assertAlmostEqual(grade[0], 0, places=4)
        self.assertAlmostEqual(grade[-1], 0, places=4)

    def test_session_reader_authenticates_and_publishes_the_newest_plan(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
            ext = Path(tmp)
            listener.bind(("127.0.0.1",0))
            listener.listen()
            listener.settimeout(2)
            (ext/"live_audio.txt").write_text(str(listener.getsockname()[1]))
            (ext/"stream.txt").write_text("0123456789abcdef\nradio https://example.test/stream\n")
            (ext/"live_revision.txt").write_text("0")
            (ext/"live_order.txt").write_text(" ".join(songroute.PROFILES))
            session = songradio.Session(ext)
            self.addCleanup(session.close)
            session.poll()
            with listener.accept()[0] as peer:
                peer.settimeout(2)
                self.assertEqual(peer.recv(16),b"0123456789abcdef")
                peer.sendall(b"\1")
                for block in np.array_split(music(), 100):
                    peer.sendall(block.tobytes())
                    session.poll()
                for _ in range(4):
                    session.poll()
                self.assertEqual((ext/"live_revision.txt").read_text(), "1")
                self.assertEqual(len((ext/"live_turns.csv").read_text().splitlines()),385)

    def test_watcher_reads_audio_until_exit_and_restores_even_if_stream_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder/"race.ini"
            ext = folder/"extension"
            ext.mkdir()
            (ext/"live_audio.txt").touch()
            multiplayer._backup(path).write_text(json.dumps(dict(digest="session", watcher=os.getpid(),
                                                                  live=dict(folder=tmp))))
            with patch.object(multiplayer.system, "running", side_effect=[True, True, True, False]), \
                 patch.object(multiplayer.time, "sleep"), patch.object(multiplayer, "restore") as restore, \
                 patch.object(songradio, "Session") as reader:
                reader.return_value.poll.side_effect = [ConnectionResetError(), None]
                multiplayer.cleanup(path, "session")
                reader.assert_called_once_with(ext)
                self.assertEqual(reader.return_value.poll.call_count, 2)
                self.assertTrue(reader.return_value.close.called)
                restore.assert_called_once_with(path)

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT needed for radio")
    def test_rolling_plans_in_live_physics_and_reverse(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ext = folder/"extension"
            notes = songradio.analyse(music().tobytes())
            songlive.start(folder, "route", notes, rolling=True, station="fip", design="ice",
                           following=["ocean"], profile="downhill", lanes=3, mixed_lanes=True)
            self.assertIn("rolling", (ext/"live.txt").read_text())
            grid = np.loadtxt(ext/"live.csv", delimiter=",")[:49]
            np.testing.assert_allclose(grid[:,1:3], 0, atol=1e-8)
            songradio.publish(ext, songradio.analyse(music(reverse=True).tobytes()), 1)
            subprocess.run(["luajit", "engine/tests/songlive.lua", str(ext), "radio"], cwd=ROOT, check=True)
