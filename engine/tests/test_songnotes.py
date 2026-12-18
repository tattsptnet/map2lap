"""What happens when in a recording: its notes and drum hits, beats and parts."""
import io
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from app import songnotes


def recording(signal, rate):
    """A WAV stream of signal. Pure."""
    import soundfile as sf
    stream = io.BytesIO()
    sf.write(stream, signal, rate, "PCM_16", format="WAV")
    stream.seek(0)
    return stream


def drums(seconds, gap=.5, rate=22050, first=.25):
    """Noise bursts of a few milliseconds every gap seconds, and when they start. Pure."""
    t = np.arange(int(rate*seconds))/rate
    since = np.where(t < first, np.inf, (t-first) % gap)
    noise = np.random.default_rng(3).uniform(-1, 1, len(t))
    return .5*noise*np.exp(-since*120), np.arange(first, seconds, gap)


def melody(hertz, seconds=1., rate=22050):
    """Held notes one after another. Each fades in for 30 ms, so it begins without a drum hit. Pure."""
    t = np.arange(int(rate*seconds))/rate
    shape = np.minimum(1, np.minimum(t, seconds-t)/.03)
    return np.concatenate([.4*shape*np.sin(2*np.pi*h*t) for h in hertz])


def times(notes, source, band=None):
    return np.array([o["t"] for o in notes["source_onsets"] if o["source"] == source and band in (None, o["band"])])


class SongNotes(unittest.TestCase):
    def test_drum_hits_and_beats_are_found_where_they_are_played(self):
        for rate in (22050, 44100, 48000):
            with self.subTest(rate=rate):
                signal, hits = drums(30, rate=rate)
                notes = songnotes.measure(recording(signal, rate))
                found = times(notes, "perc")
                for hit in hits[1:-1]:
                    self.assertLess(abs(found-hit).min(), .03)
                self.assertLess(len(found), 1.2*len(hits))
                self.assertAlmostEqual(notes["bpm"], 120, delta=1)
                np.testing.assert_allclose(np.diff(notes["beat_times"]), .5, atol=.01)

    def test_melody_notes_are_told_from_drums_by_their_pitch(self):
        line = [110, 660, 165, 880]*8
        notes = songnotes.measure(recording(melody(line), 22050))
        low, middle = times(notes, "harmonic", 0), times(notes, "harmonic", 1)
        # Low notes begin at even seconds and the higher ones at odd ones. Only the stronger third of them counts.
        self.assertGreater(len(low), 3)
        self.assertGreater(len(middle), 3)
        self.assertLess(abs((low+.5) % 2-.5).max(), .12)
        self.assertLess(abs((middle+1.5) % 2-.5).max(), .12)

    def test_a_loud_part_starts_a_section_and_ranks_above_the_quiet_one(self):
        signal, _ = drums(60)
        signal *= np.where(np.arange(len(signal)) < 30*22050, .15, 1.)
        quiet, loud = songnotes.measure(recording(signal, 22050))["sections"]
        self.assertAlmostEqual(loud["start_t"], 30, delta=1.5)
        self.assertLess(quiet["climax_score"], loud["climax_score"])
        self.assertEqual(quiet["end_t"], loud["start_t"])

    def test_silence_and_clips_without_a_beat_invent_nothing(self):
        silent = songnotes.measure(recording(np.zeros(22050*3), 22050))
        self.assertEqual((silent["source_onsets"], silent["beat_times"]), ([], []))
        self.assertEqual(songnotes.measure(recording(np.zeros(500), 22050)), {})


if __name__ == "__main__":
    unittest.main()
