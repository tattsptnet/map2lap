"""Circuit design and the common speed model for installed and procedural lines."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
import circuitstats


class ReferenceTest(unittest.TestCase):
    def test_round_track_has_one_speed_and_no_braking_even_across_timing(self):
        theta = np.linspace(0, 2*np.pi, 721)
        p = np.column_stack((100*np.sin(theta), 0*theta, 100*np.cos(theta)))
        row = circuitstats.profile(p)
        self.assertAlmostEqual(row["turn_deg_km"], 360/.6283, delta=1)
        self.assertAlmostEqual(row["min_kmh"], 3.6*np.sqrt(12*100), delta=1)
        self.assertEqual(row["brakes"], 0)
        self.assertEqual(row["climb_m"], 0)
        self.assertEqual(len(row["thirds"]), 3)
        for sector in row["thirds"]:
            self.assertAlmostEqual(sector["turn_deg"], 120, delta=2)
            self.assertAlmostEqual(sector["mean_kmh"], row["min_kmh"], delta=1)

    def test_a_second_brake_needs_a_full_recovery_even_across_start(self):
        for offset in range(7):
            speeds = np.roll([90., 135., 110., 215., 75., 210., 205.], offset)
            self.assertEqual(len(circuitstats.braking(speeds)), 2)


class RaceTest(unittest.TestCase):
    def test_circuit_export_uses_the_music_plan_without_an_open_stage(self):
        from track import songrace, songtrack
        song = dict(energy=[.55]*100, duration=100, window_dt=1.)
        with patch.object(songtrack, "_write", side_effect=lambda rows, *a, **kw: rows):
            road = songtrack.build_song(song, "Tone", None, kind="circuit")
        np.testing.assert_array_equal(road, songrace.frames(song))

    def test_lap_percentage_scales_the_song_including_short_clips_and_keeps_the_seam(self):
        from track import songrace, songtrack
        for seconds in (12, 144):
            song = dict(energy=[.55]*seconds, duration=seconds, window_dt=1.)
            base = songrace.frames(song)[-1, 0]
            for percent, lanes in ((100, 2), (237, 5), (500, 6)):
                with patch.object(songtrack, "_write", side_effect=lambda rows, *a, **kw: rows):
                    lap = songtrack.build_song(song, "Tone", None, kind="circuit", setting=str(percent), lanes=lanes)
                np.testing.assert_array_equal(lap[0, 1:], lap[-1, 1:])
                np.testing.assert_allclose(np.linalg.norm(lap[:, 4:7], axis=1), 2.5*lanes)
                length = np.linalg.norm(np.diff(lap[:, 1:4], axis=0), axis=1).sum()
                self.assertAlmostEqual(length, base*percent/100, places=3)

    def test_curviness_varies_steering_without_changing_lap_length_or_seam(self):
        from track import songrace, songtrack
        notes = [dict(t=t+offset, band=band, strength=power)
                 for i, t in enumerate(range(12, 169, 12))
                 for offset, band, power in ((0., i%2, 1.), (4., 2-i%2, .5))]
        song = dict(energy=[.5]*180, duration=180, window_dt=1., beat_times=np.arange(0., 180., .5), source_onsets=notes)
        base = songrace.frames(song)
        steering = []
        for value in (50, 100, 150):
            with patch.object(songtrack, "_write", side_effect=lambda rows, *a, **kw: rows):
                lap = songtrack.build_song(song, "Accents", None, kind="circuit", curviness=value)
            if value == 100:
                np.testing.assert_array_equal(lap, base)
            np.testing.assert_array_equal(lap[0, 1:], lap[-1, 1:])
            np.testing.assert_array_equal(lap[:, 0], base[:, 0])
            chord = np.diff(lap[:, 1:4], axis=0)
            self.assertAlmostEqual(np.linalg.norm(chord, axis=1).sum(), base[-1, 0])
            yaw = np.unwrap(np.arctan2(chord[:, 0], -chord[:, 2]))
            steering.append(abs(np.diff(yaw)).sum())
        self.assertTrue(np.all(np.diff(steering) > 0), steering)

    def test_longer_circuits_reveal_notes_between_the_original_accents(self):
        from track import songrace, songcourse
        # The strong downbeats set the original bends. Quieter hits in the
        # same bars have their own pitch and only room on a longer course.
        beats = np.arange(0., 180., .5)
        notes = [dict(t=t+offset, band=band, strength=power)
                 for i, t in enumerate(range(12, 169, 12))
                 for offset, band, power in ((0., i%2, 1.), (1.5, 2-i%2, .5))]
        song = dict(energy=[.5]*180, duration=180, window_dt=1., beat_times=beats, source_onsets=notes)
        pace = songcourse.Pace(song)
        def plan(percent):
            length = pace.metres(180)*percent/100
            apex, _, _ = songrace._plan(song, pace, length)
            return np.round(apex*180/length, 4)
        original = plan(100)
        extra = plan(300)
        np.testing.assert_array_equal(original, np.arange(12, 169, 12))
        self.assertTrue(set(original) <= set(extra))
        self.assertTrue(set(extra)-set(original))
        self.assertTrue(set(extra) <= {note["t"] for note in notes})
        def outline(percent):
            lap = songrace.frames(song, percent)
            t = np.linspace(0., lap[-1, 0], 501)
            return np.array([np.interp(t, lap[:, 0], lap[:, i])/t[-1] for i in (1, 3)])
        self.assertFalse(np.allclose(outline(100), outline(300), atol=.005))

    def test_moving_a_note_moves_its_apex_and_the_length_of_both_links(self):
        from track import songrace
        for at in (70., 74.):
            times = [12, 21, 33, 38, 51, 60, at, 82, 91, 108, 116, 128, 139, 150, 162]
            notes = [dict(t=t, strength=1., band=2*(i%2), source="harmonic") for i, t in enumerate(times)]
            song = dict(energy=[.5]*180, window_dt=1., duration=180, bpm=120., notes=dict(source_onsets=notes))
            rows = songrace.frames(song)
            np.testing.assert_array_equal(rows, songrace.frames(song))
            yaw = np.unwrap(np.arctan2(np.diff(rows[:, 1]), -np.diff(rows[:, 3])))
            k = abs(np.diff(yaw))
            peaks = rows[1:-1, 0][(k > np.roll(k, 1)) & (k >= np.roll(k, -1)) & (k > .001)]
            # At this energy each second contributes 30 m. Both neighbours stay put.
            for t in (60., at, 82.):
                self.assertLessEqual(min(abs(peaks-30*t)), 2.)

    def test_longer_musical_approach_rounds_the_entry_without_moving_the_exit(self):
        from track import songrace
        # The preceding interval grows from 6 s to 18 s, the next remains
        # 6 s. The peak and exit stay put while the driver can turn in earlier.
        edges = []
        for before in (64., 52.):
            times = [10, 19, 27, 35, 44, before, 70, 76, 84, 99, 114, 125, 137, 150, 164]
            notes = [dict(t=t, strength=1., band=2*(i%2), source="harmonic") for i, t in enumerate(times)]
            rows = songrace.frames(dict(energy=[.5]*180, duration=180, window_dt=1., source_onsets=notes))
            k = abs(np.diff(np.unwrap(np.arctan2(np.diff(rows[:, 1]), -np.diff(rows[:, 3])))))
            at = rows[1:-1, 0]
            peak = np.argmin(abs(at-70*30))
            self.assertAlmostEqual(k[peak], k[peak-2:peak+3].max())
            straight = at[k < 1e-8]
            edges.append((straight[straight < at[peak]].max(), straight[straight > at[peak]].min()))
        self.assertLess(edges[1][0], edges[0][0]-20)
        self.assertAlmostEqual(edges[1][1], edges[0][1], delta=2)

    def test_sustained_phrase_connects_three_apexes_but_leaves_the_quiet_approach(self):
        from track import songrace, songcourse
        # Identical spacing in time. The music holds its energy between
        # the 60, 72 and 84 s accents, then drops back to the verse.
        times = np.arange(12, 180, 12)
        notes = [dict(t=t, strength=1., band=2*(i%2), source="harmonic") for i, t in enumerate(times)]
        energy = np.full(180, .35)
        energy[60:84] = .95
        song = dict(energy=energy, duration=180, window_dt=1., source_onsets=notes)
        rows = songrace.frames(song)
        pace = songcourse.Pace(song)
        at = rows[1:-1, 0]
        k = np.diff(np.unwrap(np.arctan2(np.diff(rows[:, 1]), -np.diff(rows[:, 3]))))
        before, first, second, third = np.searchsorted(at, [pace.metres(t) for t in (48, 60, 72, 84)])
        self.assertGreater(np.sum(abs(k[before:first]) < 1e-7), 20)
        for start, end in ((first, second), (second, third)):
            change = k[start:end]
            self.assertLess(k[start]*k[end], 0.)
            self.assertEqual(np.count_nonzero(np.diff(np.signbit(change))), 1)
            self.assertLessEqual(np.sum(abs(change) < 1e-7), 1)
            self.assertGreater(abs(change[len(change)//4]), .002)
            self.assertGreater(abs(change[3*len(change)//4]), .002)

    def test_linked_same_direction_keeps_steering_between_both_peaks(self):
        from track import songrace
        # A long right hander with a second apex must never go straight
        # between the two steering maxima.
        d = np.linspace(0., 2400., 1201)
        apex = np.arange(300., 2400., 300.)
        spans = np.full((len(apex), 2), 100.)
        links = np.array([False, True, False, False, True, False])
        path = songrace._close(d, np.diff(d), apex, np.zeros(len(apex)), spans, links)
        k = np.diff(np.unwrap(np.angle(np.diff(path))))
        for i in (1, 4):
            part = k[int(apex[i]/2)-1:int(apex[i+1]/2)]
            self.assertGreater(part.min(), 0.)
            self.assertLess(part.min(), min(part[0], part[-1]))
            self.assertLessEqual(part.max(), max(part[0], part[-1])+1e-7)

    def test_reversing_the_melodic_contour_mirrors_the_lap(self):
        from track import songrace
        paths = []
        for first in (0, 1):
            notes = [dict(t=t, strength=1., band=2*((i+first)%2), source="harmonic")
                     for i, t in enumerate(range(12, 170, 10))]
            rows = songrace.frames(dict(energy=[.5]*180, duration=180, window_dt=1., source_onsets=notes))
            paths.append(rows[:, [1, 3]])
        np.testing.assert_allclose(paths[0], paths[1]*[-1, 1], atol=1e-6)

    def test_timing_of_sustained_level_changes_without_notes(self):
        from track import songrace
        song = dict(energy=np.repeat([.3, .9, .4, .7, .2, .6, .35, .8, .2], 20), duration=180, window_dt=1.)
        rows = songrace.frames(song)
        yaw = np.unwrap(np.arctan2(np.diff(rows[:, 1]), -np.diff(rows[:, 3])))
        k = abs(np.diff(yaw))
        peaks = rows[1:-1, 0][(k > np.roll(k, 1)) & (k >= np.roll(k, -1)) & (k > .001)]
        for station in np.cumsum(24+12*song["energy"])[19:-1:20]:
            self.assertLessEqual(min(abs(peaks-station)), 2.)

    def test_hills_do_not_move_a_note_along_the_driving_surface(self):
        from track import songrace
        song = dict(energy=np.repeat([.3, .99, .35], 60), duration=180, window_dt=1.)
        rows = songrace.frames(song)
        travelled = np.cumsum(np.linalg.norm(np.diff(rows[:, 1:4], axis=0), axis=1))
        np.testing.assert_allclose(travelled, rows[1:, 0], atol=1e-6, rtol=0.)

    def test_section_markers_can_steer_even_with_a_flat_level_and_no_notes(self):
        from track import songrace
        song = dict(energy=[.5]*180, duration=180, window_dt=1.)
        rows = songrace.frames(dict(song, sections=[dict(start_t=t) for t in (12, 31, 43, 60, 74, 89, 101, 135, 150)]))
        yaw = np.unwrap(np.arctan2(np.diff(rows[:, 1]), -np.diff(rows[:, 3])))
        k = abs(np.diff(yaw))
        self.assertGreater(k[np.argmin(abs(rows[1:-1, 0]-30*74))], .001)

    def test_a_short_clip_uses_the_music_even_when_it_only_fits_two_turns(self):
        from track import songrace
        song = dict(energy=[.5]*30, duration=30, window_dt=1.)
        flat = songrace.frames(song)
        np.testing.assert_array_equal(flat[:, 2], 0.)
        dynamic = songrace.frames(dict(song, energy=np.repeat([.25, .95, .45], 10)))
        self.assertGreater(np.ptp(dynamic[:, 2]), 1.)

    def test_short_and_long_laps_have_room_for_mixed_width_runoff_and_pit(self):
        from track import songrace, songpit
        for seconds in (2, 36, 90, 237, 900):
            song = dict(energy=np.resize([.2, .7, .9, .8], seconds), duration=seconds, bpm=98., window_dt=1.)
            lap = songrace.frames(song)
            np.testing.assert_array_equal(lap[0, 1:], lap[-1, 1:])
            d = lap[:, 0]
            self.assertAlmostEqual(d[-1], max(1000., np.sum(24+12*song["energy"])), places=4)
            self.assertLessEqual(np.diff(d).max(), 2.001)
            self.assertLess(abs(np.diff(lap[:, 2])/np.diff(d)).max(), .06)
            grid = np.minimum(d, d[-1]-d) <= songpit.ACCESS_END
            np.testing.assert_allclose(lap[grid, 1:3], 0, atol=1e-5)
            np.testing.assert_allclose(lap[grid, 4:7], np.tile([7.5, 0, 0], (grid.sum(), 1)), atol=1e-5)
            xy = lap[:-1:5, [1, 3]]
            m = d[:-1:5]
            for i in range(0, len(m), 100):
                gap = abs(m[i:i+100, None]-m)
                near = np.minimum(gap, d[-1]-gap) > 125
                delta = xy[i:i+100, None]-xy
                self.assertGreater(np.linalg.norm(delta[near], axis=1).min(), 50)

    def test_break_in_music_changes_the_actual_bends(self):
        from track import songrace
        angles = []
        for begin in (45, 114):
            energy = np.full(180, .85)
            energy[begin:begin+20] = .25
            rows = songrace.frames(dict(energy=energy, duration=180, window_dt=1.))
            angles.append(abs(np.diff(np.unwrap(np.arctan2(np.diff(rows[:, 1]), -np.diff(rows[:, 3]))))))
        self.assertGreater(np.sum(abs(angles[0]-angles[1])), np.pi)


if __name__ == "__main__":
    unittest.main()
