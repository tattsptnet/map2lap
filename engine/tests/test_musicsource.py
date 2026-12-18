"""Offline demo, song catalogue and local song imports for the music generator."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from app import musicsource


def pulse_song():
    """Return a WAV with a quiet bar and a louder 120 BPM section. Pure."""
    rate = 8000
    t = np.arange(rate * 12) / rate
    signal = np.sin(t * 2 * np.pi * 220) * np.exp(-10 * (t % 0.5))
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes((signal * np.where(t < 2, 400, 16000)).astype("<i2").tobytes())
    return stream.getvalue()


class BundledMusic(unittest.TestCase):
    def test_jupiter_is_the_only_bundled_song_and_plays_offline(self):
        import soundfile as sf
        with tempfile.TemporaryDirectory() as tmp, patch.object(musicsource, "CATALOG", Path(tmp)), \
                patch.object(musicsource, "IMPORTS", Path(tmp)), patch.object(musicsource, "DEMO", Path(tmp)):
            songs = musicsource.songs()
            self.assertEqual([song["title"] for song in songs], ["Jupiter"])
            song = songs[0]
            title, track = musicsource.analysis(song["id"], saved_only=True)
            self.assertEqual(title, song["title"])
            self.assertTrue(track["notes"]["source_onsets"])
            audio = sf.info(musicsource.playback(song["id"]))
            self.assertEqual(audio.subtype, "VORBIS")
            self.assertAlmostEqual(audio.duration, song["duration"], delta=.1)
            # A local copy of the same catalogue entry keeps its existing track ID.
            folder = Path(tmp, "Jupiter")
            folder.mkdir()
            (folder / "track.json").write_text("{}")
            self.assertEqual([s["id"] for s in musicsource.songs()], [song["id"]])


class MusicSources(unittest.TestCase):
    def test_preview_reads_the_saved_notes_without_measuring_audio(self):
        folder = self.root / "imports/upload-quiet"
        folder.mkdir(parents=True)
        (folder/"title").write_text("Quiet")
        (folder/"track.json").write_text('{"energy":[0.4]}')
        (folder/"audio.wav").write_bytes(pulse_song())
        with patch.object(musicsource.songnotes, "measure", side_effect=AssertionError):
            _, track = musicsource.analysis("upload-quiet", saved_only=True)
            self.assertNotIn("notes", track)
            (folder/"notes.json").write_text('{"version":1,"energy":[0.8]}')
            _, track = musicsource.analysis("upload-quiet", saved_only=True)
            self.assertEqual(track["notes"]["energy"], [.8])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for key, name in (("IMPORTS", "imports"), ("CATALOG", "catalog"), ("BUNDLED", "songs"), ("DEMO", "demo.ogg")):
            self.enterContext(patch.object(musicsource, key, self.root / name))

    def test_no_songs_remain_after_removing_the_bundled_music(self):
        self.assertEqual(musicsource.songs(), [])

    def test_local_demo_is_available_when_present(self):
        import soundfile as sf
        samples, rate = sf.read(io.BytesIO(pulse_song()))
        sf.write(musicsource.DEMO, samples, rate)
        [demo] = musicsource.songs()
        title, track = musicsource.analysis(demo["id"])
        self.assertEqual(title, "Synth Demo")
        self.assertEqual(track["duration"], 12)
        self.assertEqual(musicsource.playback(demo["id"]), musicsource.DEMO)

    def test_import_survives_reload_and_preserves_rhythm(self):
        raw = pulse_song()
        song = musicsource.upload("../Pulse.wav", raw)
        self.assertEqual(song, musicsource.upload("renamed.wav", raw))
        self.assertIn(song, musicsource.songs())
        self.assertEqual(song["duration"], 12)
        self.assertAlmostEqual(song["bpm"], 120, delta=5)
        title, track = musicsource.analysis(song["id"])
        import soundfile as sf
        audio = musicsource.playback(song["id"])
        self.assertEqual((sf.info(audio).subtype, sf.info(audio).frames), ("VORBIS", 96000))
        self.assertEqual(musicsource.playback(song["id"]).read_bytes(), audio.read_bytes())
        self.assertEqual(title, "Pulse")
        self.assertEqual(track["duration"], 12)
        self.assertLess(float(np.mean(track["energy"][:32])), float(np.mean(track["energy"][64:])))
        self.assertAlmostEqual(track["bpm"], 120, delta=5)

    def test_an_import_gets_the_notes_a_catalogue_song_has(self):
        from app import songnotes
        with patch.object(songnotes, "measure", wraps=songnotes.measure) as measure:
            song = musicsource.upload("Pulse.wav", pulse_song())
            measure.assert_called_once()
            track = musicsource.analysis(song["id"])[1]
            # Two hits a second, each with its time, strength and band.
            hits = [o["t"] for o in track["notes"]["source_onsets"] if o["source"] == "perc"]
            self.assertAlmostEqual(len(hits), 24, delta=4)
            measure.assert_called_once()
            # An import from before gets them at its next build.
            (musicsource.IMPORTS / song["id"] / songnotes.FILE).unlink()
            self.assertEqual(musicsource.analysis(song["id"])[1]["notes"], track["notes"])
            self.assertEqual(measure.call_count, 2)
            # A newer way to measure replaces what an older version saved, and so does a damaged file.
            saved = musicsource.IMPORTS / song["id"] / songnotes.FILE
            for text in (json.dumps({"version": 0}), "{", "[]"):
                saved.write_text(text)
                self.assertEqual(musicsource.analysis(song["id"])[1]["notes"], track["notes"])
            self.assertEqual(measure.call_count, 5)
        # A folder that cannot be written to still builds.
        saved.unlink()
        with patch.object(Path, "write_text", side_effect=PermissionError):
            self.assertEqual(musicsource.analysis(song["id"])[1]["notes"], track["notes"])
        # Highway and Circuit still read the loudness of every 50 ms.
        self.assertAlmostEqual(track["window_dt"], .05)

        folder = self.root / "catalog" / "Example"
        folder.mkdir(parents=True)
        baked = {**track["notes"], "sections": [{"start_t": 0, "climax_score": .5}]}
        own = {key: value for key, value in baked.items() if key != "sections"}
        (folder / "track.json").write_text(json.dumps(
            {"format": "godosurf-track/2", "track": own, "ride": {"sections": baked["sections"]}}))
        listed = next(s for s in musicsource.songs() if s["title"] == "Example")
        self.assertEqual(musicsource.analysis(listed["id"])[1]["notes"], baked)

    def test_every_listed_song_can_be_removed(self):
        song = musicsource.upload("Pulse.wav", pulse_song())
        for title in ("Example", "Second"):
            folder = self.root / "catalog" / title
            folder.mkdir(parents=True)
            (folder / "track.json").write_text("{}")
        catalogued = next(s["id"] for s in musicsource.songs() if s["title"] == "Example")
        musicsource.DEMO.write_bytes(b"demo audio")
        for other in ("../catalog/Example", "upload-*", None):
            self.assertFalse(musicsource.removable(other))
            self.assertFalse(musicsource.remove(other))
        self.assertTrue(musicsource.removable(song["id"]))
        self.assertTrue(musicsource.remove(song["id"]))
        self.assertEqual([s["title"] for s in musicsource.songs()], ["Example", "Second", "Synth Demo"])
        # A locked file can leave the renamed folder behind: it must not come back as a song.
        with patch.object(musicsource.shutil, "rmtree"):
            self.assertTrue(musicsource.remove(catalogued))
        self.assertEqual([s["title"] for s in musicsource.songs()], ["Second", "Synth Demo"])
        self.assertTrue(musicsource.remove("demo"))
        self.assertEqual([s["title"] for s in musicsource.songs()], ["Second"])
        self.assertFalse(musicsource.removable("demo"))
        self.assertEqual(list((self.root / "imports").iterdir()), [])
        # The same recording can be imported again.
        self.assertEqual(musicsource.upload("Pulse.wav", pulse_song()), song)

    def test_catalogue_reuses_original_analysis(self):
        folder = self.root / "catalog" / "Example"
        folder.mkdir(parents=True)
        track = {"duration": 12, "energy": [0.2, 0.8], "bpm": 105, "window_dt": 6}
        (folder / "track.json").write_text(json.dumps({"format": "godosurf-track/2", "track": track}))
        song = next(s for s in musicsource.songs() if s["title"] == "Example")
        self.assertEqual(musicsource.analysis(song["id"]), ("Example", track))
        self.assertEqual((song["duration"], song["bpm"]), (12, 105))
        # A changed analysis is read again.
        (folder / "track.json").write_text(json.dumps({"format": "godosurf-track/2", "track": {**track, "bpm": 98.5}}))
        self.assertEqual(musicsource.songs()[0]["bpm"], 98.5)
        with self.assertRaisesRegex(ValueError, "audio"):
            musicsource.playback(song["id"])
        (folder / "playback.ogg").write_bytes(b"catalogue audio")
        self.assertEqual(musicsource.playback(song["id"]), folder / "playback.ogg")

    def test_mixed_lanes_of_a_route_rank_the_parts_of_a_catalogue_song(self):
        from track import songroute
        folder = self.root / "catalog" / "Three parts"
        folder.mkdir(parents=True)
        sections = [dict(start_t=t, start_d=d, mean_energy=e) for t, d, e in ((0, 0, .55), (20, 900, .65), (40, 1650, .6))]
        profile = dict(initial_max_lane=2, transitions=[
            dict(boundary_d=900, to_max_lane=3), dict(boundary_d=1650, to_max_lane=2)])
        track = dict(duration=60, energy=[.6]*60, bpm=120, window_dt=1.)
        data = dict(format="godosurf-track/2", track=track, lane_layout="mixed",
                    ride=dict(sections=sections, lane_profile=profile))
        (folder/"track.json").write_text(json.dumps(data))
        song = next(s for s in musicsource.songs() if s["title"] == "Three parts")
        _, analysis = musicsource.analysis(song["id"])
        for scale in (100, 300):
            road = songroute.frames(analysis, scale, mixed_lanes=True)
            # At 100% the tenth second (312 m) is still on the 180 m merge after the pit exit.
            samples = np.searchsorted(road[:,0], np.array([12,30,50])*(24+12*.6)*scale/100)
            # The 20-second peak fits both tapers and the full-width hold only on the longer stage.
            np.testing.assert_allclose(np.linalg.norm(road[samples,4:7], axis=1), [4, 6 if scale == 300 else 4, 4])

    def test_bad_upload_does_not_enter_library(self):
        for name, raw in (("bad.wav", b"invalid"), ("bad.exe", pulse_song())):
            with self.assertRaises(ValueError):
                musicsource.upload(name, raw)
        self.assertEqual(musicsource.songs(), [])
        with self.assertRaises(ValueError):
            musicsource.analysis("../Example")


if __name__ == "__main__":
    unittest.main()
