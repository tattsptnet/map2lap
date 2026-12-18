"""The music Route is a narrow mountain or country road that follows its song and never meets itself."""
from pathlib import Path
import sys
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from track import songcourse, songpit, songroute, songscenery

STEP = .05


def song(melody, seconds=4., level=.6, bpm=120.):
    """Song analysis whose melody moves between heights (0 bass, 1 middle, 2 high), each held for some seconds.

    seconds and level: one number, or one for each height. Pure."""
    seconds, level = np.broadcast_to(seconds, len(melody)), np.broadcast_to(level, len(melody))
    ends = np.cumsum(seconds)
    at = np.arange(0, ends[-1], .25)
    part = np.searchsorted(ends, at, side="right")
    onsets = [dict(t=float(t), strength=.8, band=int(melody[k]), source="harmonic", provenance="primary")
              for t, k in zip(at, part)]
    energy = level[np.searchsorted(ends, np.arange(0, ends[-1], STEP), side="right")]
    notes = dict(window_dt=STEP, duration=float(ends[-1]), energy=energy, band_energy=[energy]*3, source_onsets=onsets)
    return dict(energy=energy, duration=float(ends[-1]), window_dt=STEP, bpm=bpm, notes=notes)


def tune(seed, seconds=240.):
    """A made-up song: melody and loudness wander on their own, each note as likely long as short. Pure."""
    rng = np.random.default_rng(seed)
    held = rng.uniform(1, 9, int(seconds/5))
    return song(rng.choice(3, len(held), p=[.25, .5, .25]), held, rng.uniform(.1, 1, len(held)))


def lively(seed, seconds=240.):
    """A made-up song whose melody changes with every second note, so a longer road finds more of it. Pure."""
    rng = np.random.default_rng(seed)
    parts = np.repeat(rng.uniform(.2, 1, int(seconds/10)), 20)
    return song(rng.choice(3, len(parts), p=[.3, .4, .3]), .5, parts)


def bends(rows):
    """Metres, heading change per metre and gradient between the centre points of rows. Pure."""
    delta = np.diff(rows[:, 1:4], axis=0)
    flat = np.hypot(delta[:, 0], delta[:, 2])
    yaw = np.unwrap(np.arctan2(delta[:, 0], -delta[:, 2]))
    return rows[1:-1, 0], np.diff(yaw)/((flat[1:]+flat[:-1])/2), (delta[:, 1]/flat)[1:]


def corners(rows, least=12.):
    """Signed angles in degrees of the single bends. Pure."""
    at, bend, _ = bends(rows)
    turn = bend*np.gradient(at)
    runs = np.split(turn, np.flatnonzero(np.diff(np.sign(np.where(abs(bend) < 1/2000, 0, bend))))+1)
    angles = np.rad2deg([run.sum() for run in runs])
    return angles[abs(angles) > least]


def crossings(line):
    """How often the segments of a plan polyline cross each other, neighbours left out. Pure."""
    a, b = line[:-1], line[1:]
    def side(p, q, r):
        return (q[..., 0]-p[..., 0])*(r[..., 1]-p[..., 1]) - (q[..., 1]-p[..., 1])*(r[..., 0]-p[..., 0])
    found = 0
    for i in range(len(a)-2):
        c, d = a[i+2:], b[i+2:]
        found += int(((side(a[i], b[i], c)*side(a[i], b[i], d) < 0) & (side(c, d, a[i])*side(c, d, b[i]) < 0)).sum())
    return found


def full_deck(rows):
    """Left edge, centre and right edge with the approach before the start and the runout behind the finish. Pure."""
    centre, edge = rows[:, 1:4], rows[:, 4:7]
    forward = np.cross(rows[[0, -1], 7:10], edge[[0, -1]]/np.linalg.norm(edge[[0, -1]], axis=1)[:, None])
    centre = np.vstack((centre[0]-songpit.APPROACH*forward[0], centre, centre[-1]+songpit.RUNOUT*forward[1]))
    edge = np.vstack((edge[0], edge, edge[-1]))
    return songpit.perimeter_rows(np.stack((centre-edge, centre, centre+edge), axis=1), circuit=False)


def perimeter(rows):
    """Left and right wall lines in plan of a whole stage, and the runoff beyond both shoulders. Pure."""
    deck = full_deck(rows)
    centre, edge = deck[:, 1], deck[:, 2]-deck[:, 1]
    field = songroute.fields(centre, edge)
    pit = songpit.PitLane(deck, circuit=False)
    left, right = songscenery.field_edges(centre, edge, pit.width(pit.deck.distance), field)
    return left[:, [0, 2]], right[:, [0, 2]], field


def hairpins(rows):
    """Where the road turns round within a radius of 30 m. No real one measures exactly 180 degrees: those of
    Transfăgărășan and Großglockner turn by 136 to 218. Pure."""
    at, bend, _ = bends(rows)
    turn = bend*np.gradient(at)
    runs = np.split(np.arange(len(at)), np.flatnonzero(np.diff(np.sign(np.where(abs(bend) < 1/2000, 0, bend))))+1)
    return [at[run].mean() for run in runs if abs(np.rad2deg(turn[run].sum())) > 136 and abs(bend[run]).max() > 1/30]


class SongRoute(unittest.TestCase):
    def test_curviness_changes_steering_at_the_same_stage_length(self):
        counts, steering = [], []
        for seed in range(3):
            analysis = lively(seed, 90)
            roads = [songroute.frames(analysis, 230, curviness=c) for c in (50, 100, 150)]
            np.testing.assert_array_equal(roads[1], songroute.frames(analysis, 230))
            counts.append([len(corners(rows)) for rows in roads])
            steering.append([abs(corners(rows)).sum() for rows in roads])
            for rows in roads:
                self.assertAlmostEqual(rows[-1, 0], roads[1][-1, 0])
                self.assertLessEqual(abs(bends(rows)[1]).max(), 1/(songroute.MIN_INSIDE+songroute.LANE)+1e-6)
        for values in (counts, steering):
            self.assertTrue(np.all(np.diff(np.sum(values, axis=0)) > 0), values)

    def test_profiles_keep_the_plan_and_round_crests_between_level_gates(self):
        for analysis in (tune(0), song([1]*12, 8., .2), song([1]*4, 4., .3)):
            base = songroute.frames(analysis, 100, True, 3)
            np.testing.assert_array_equal(base, songroute.frames(analysis, 100, True, 3, profile="mountain"))
            for profile, up, down in (("downhill", .04, .12), ("alpine", .12, .12), ("extreme", .18, .18)):
                with self.subTest(profile=profile, duration=analysis["duration"]):
                    rows = songroute.frames(analysis, 100, True, 3, profile=profile)
                    np.testing.assert_array_equal(rows[:, [0,1,3]], base[:, [0,1,3]])
                    at, _, grade = bends(rows)
                    self.assertLessEqual(grade.max(), up+1e-6)
                    self.assertGreaterEqual(grade.min(), -down-1e-6)
                    self.assertLess(abs(np.gradient(grade, at)).max(), 1/580)
                    np.testing.assert_allclose(rows[rows[:,0] <= songpit.ACCESS_END, 2], 0, atol=1e-7)
                    np.testing.assert_allclose(rows[rows[:,0] >= rows[-1,0]-20, 2], rows[-1,2], atol=1e-7)
                    if profile == "downhill":
                        self.assertLess(rows[-1,2], 0)
                    else:
                        self.assertLess(grade.min(), 0)
                        self.assertGreater(grade.max(), 0)

    def test_extreme_has_steeper_climbs_and_descents_even_with_a_held_note(self):
        analysis = song([1]*24, 5., .2)
        alpine, extreme = [bends(songroute.frames(analysis, profile=p))[2] for p in ("alpine", "extreme")]
        self.assertGreater(extreme.max(), alpine.max()*1.3)
        self.assertLess(extreme.min(), alpine.min()*1.3)
        with self.assertRaises(ValueError):
            songroute.frames(analysis, profile="unknown")

    def test_mountain_reaches_sixteen_percent_up_and_keeps_four_percent_down(self):
        analysis = song([1]*24, 5., .2)
        bass = analysis["energy"]
        analysis["notes"]["band_energy"] = [bass, bass*0, bass*0]
        rows = songroute.frames(analysis, profile="mountain")
        at, _, grade = bends(rows)
        self.assertAlmostEqual(grade.max(), .16)
        np.testing.assert_allclose(rows[rows[:,0] <= songpit.ACCESS_END, 2], 0, atol=1e-7)
        np.testing.assert_allclose(rows[rows[:,0] >= rows[-1,0]-20, 2], rows[-1,2], atol=1e-7)
        # A sustained climb immediately followed by a full counter-descent.
        grade = songroute._profile(at, np.where(at < at[-1]/2, .10, -.04),
                                   songcourse.Pace(analysis), "mountain")
        self.assertAlmostEqual(grade.max(), .16)
        self.assertAlmostEqual(grade.min(), -.04)
        self.assertLess(abs(np.gradient(grade, at)).max(), 1/580)

    def test_profile_limits_on_sustained_bass_and_short_energy_envelopes(self):
        song_data = song([1]*24, 5., .2)
        bass = song_data["energy"]
        song_data["notes"]["band_energy"] = [bass, bass*0, bass*0]
        for profile, peak in (("alpine", .12), ("extreme", .18)):
            at, _, grade = bends(songroute.frames(song_data, profile=profile))
            self.assertAlmostEqual(grade.max(), peak)
            self.assertAlmostEqual(grade.min(), -peak)
            self.assertLess(abs(np.gradient(grade, at)).max(), 1/580)
            # Pace continues at the last measured energy when the analysis ends early.
            short = dict(window_dt=1., duration=60., energy=[.3])
            with np.errstate(all="raise"):
                _, _, grade = bends(songroute.frames(short, profile=profile))
            self.assertGreater(grade.max(), .01)
            self.assertLess(grade.min(), -.01)

    def test_pit_exit_stays_level_straight_and_clear_of_lane_merges(self):
        for lanes in (2, 3, 4):
            with self.subTest(lanes=lanes):
                rows = songroute.frames(lively(2), 125, True, lanes)
                pit = rows[rows[:, 0] <= songpit.ACCESS_END]
                np.testing.assert_allclose(pit[:, 1:3], 0., atol=1e-6)
                np.testing.assert_allclose(pit[:, 3], -pit[:, 0], atol=1e-6)
                np.testing.assert_allclose(pit[:, 4], max(3, lanes)*2., atol=1e-6)
                np.testing.assert_allclose(pit[:, 5:7], 0., atol=1e-6)

    def test_the_melody_steers_right_when_it_rises_and_left_when_it_falls(self):
        rows = songroute.frames(song([1, 2, 0, 2, 1], 6.))
        self.assertEqual(np.sign(corners(rows)).tolist(), [1, -1, 1, -1])
        # From the top over the middle to the bottom is one fall.
        rows = songroute.frames(song([1, 1, 2, 1, 0, 1, 1], 6.))
        self.assertEqual(np.sign(corners(rows)).tolist(), [1, -1])

    def test_the_way_turns_freely(self):
        # A road that always returned to its first direction ran from one end of the map to the other.
        turned = []
        for seed in range(8):
            rows = songroute.frames(tune(seed))
            at = np.arange(0, rows[-1, 0], 1000.)
            step = np.diff([np.interp(at, rows[:, 0], rows[:, k]) for k in (1, 3)], axis=1)
            turned.append(np.rad2deg(np.ptp(np.unwrap(np.arctan2(step[0], -step[1])))))
        self.assertGreater(np.median(turned), 120)

    def test_one_rule_makes_light_bends_and_hairpins(self):
        # The sound rises equally fast from the middle to the top and from the bottom to the top.
        small = songroute.frames(song([1, 1, 2, 2], 6.))
        large = songroute.frames(song([1, 0, 2, 0, 1], 6.))
        angles = [abs(corners(rows)).max() for rows in (small, large)]
        self.assertLess(angles[0], 110)
        self.assertGreater(angles[1], 136)
        radii = [1/abs(bends(rows)[1]).max() for rows in (small, large)]
        self.assertLess(radii[1], .8*radii[0])
        self.assertEqual((len(hairpins(small)), len(hairpins(large))), (0, 1))

    def test_a_held_sound_is_a_straight_road(self):
        np.testing.assert_allclose(bends(songroute.frames(song([1]*8)))[1], 0, atol=1e-9)

    def test_loudness_decides_the_climb_and_not_the_bends(self):
        melody = [1, 0, 2, 1, 2, 0, 1, 1]
        quiet, loud = (songroute.frames(song(melody, 6., level)) for level in (.25, .9))
        np.testing.assert_allclose(corners(quiet), corners(loud), atol=12)
        climb = [np.ptp(rows[:, 2])/rows[-1, 0] for rows in (quiet, loud)]
        self.assertGreater(climb[0], 2*climb[1])

    def test_hairpins_follow_no_fixed_pattern(self):
        # A returning leg can lose a whole group where it must avoid the approach.
        # Sample the same songs at two lengths for the rarer groups of three or more.
        sizes = set()
        for percent in (300, 400):
            with self.subTest(percent=percent):
                groups, gaps = [], []
                for seed in range(8):
                    at = np.array(hairpins(songroute.frames(lively(seed), percent)))
                    gaps += list(np.diff(at))
                    groups += [len(g) for g in np.split(at, np.flatnonzero(np.diff(at) > 250)+1) if len(g)]
                self.assertGreater(len(gaps), 20)
                self.assertIn(1, groups)
                self.assertGreater(max(groups), 1)
                self.assertGreater(np.percentile(gaps, 90), 6*np.percentile(gaps, 10))
                sizes.update(groups)
        self.assertGreaterEqual(len(sizes), 3)

    def test_the_road_is_calmer_than_a_real_pass(self):
        turning, straight = [], []
        for seed in range(8):
            at, bend, _ = bends(songroute.frames(tune(seed)))
            turning.append(np.rad2deg((abs(bend)*np.gradient(at)).sum())/(at[-1]/1000))
            straight.append((abs(bend) < 1/1000).mean())
        # Transfăgărășan and Großglockner turn 480 degrees a kilometre, the lower Pikes Peak road 370. With as many
        # bends a Route drove like a kart track.
        self.assertGreater(np.median(turning), 150)
        self.assertLess(np.median(turning), 350)
        self.assertGreater(np.median(straight), .35)

    def test_a_longer_road_is_no_stretched_copy(self):
        # Four times the metres for each second made a wide arc of every hairpin.
        def turning(percent):
            roads = [bends(songroute.frames(lively(seed), percent)) for seed in range(3)]
            return np.median([np.rad2deg((abs(b)*np.gradient(at)).sum())/(at[-1]/1000) for at, b, _ in roads])
        self.assertGreater(turning(500), .6*turning(125))

    def test_a_song_without_notes_is_steered_by_its_loudness(self):
        for notes in (None, {}, {"source_onsets": []}):
            rows = songroute.frames(dict(song([1]*12, 5., [.2, .9]*6), notes=notes))
            self.assertGreater(len(corners(rows)), 4)

    def test_bends_grades_and_bank_stay_in_the_range_of_a_mountain_road(self):
        for seed in range(4):
            rows = songroute.frames(tune(seed), 125)
            at, bend, grade = bends(rows)
            self.assertLess(abs(bend).max(), 1/14.5)
            self.assertLessEqual(grade.max(), .16+1e-6)
            self.assertGreaterEqual(grade.min(), -.04-1e-6)
            self.assertGreater(rows[-1, 2], rows[0, 2]+20)
            # A crest or dip rounder than 350 m keeps the wheels loaded at 100 km/h.
            self.assertLess(abs(np.gradient(grade, at)).max(), 1/350)
            right = rows[:, 4:7]/np.linalg.norm(rows[:, 4:7], axis=1)[:, None]
            bank = np.rad2deg(np.arcsin(right[:, 1]))
            self.assertLess(abs(bank).max(), 7)
            # The road leans into its bends: the right edge is low in a right-hand bend.
            tight = abs(bend) > 1/60
            self.assertTrue(np.all(bank[1:-1][tight]*bend[tight] < 0))
            np.testing.assert_allclose((right*rows[:, 7:10]).sum(axis=1), 0, atol=1e-9)
            # Level and straight at both gates for the grid, the timing lines and the braking.
            for part in (rows[:15], rows[-15:]):
                np.testing.assert_allclose(part[:, 2], part[0, 2], atol=1e-6)
                np.testing.assert_allclose(bends(part)[1], 0, atol=1e-9)

    def test_a_fast_bend_leans_and_rolls_in_smoothly(self):
        rows = songroute.frames(song([1, 1, 2, 2], 6.))
        self.assertGreater(1/abs(bends(rows)[1]).max(), 200)
        bank = np.rad2deg(np.arcsin(rows[:, 5]/np.linalg.norm(rows[:, 4:7], axis=1)))
        self.assertGreater(abs(bank).max(), 2)
        # A tenth of a degree for each metre is three degrees a second at 110 km/h.
        self.assertLess((abs(np.diff(bank))/np.diff(rows[:, 0])).max(), .1)

    def test_the_road_and_its_walls_never_meet_another_part(self):
        # With Mixed lanes the third lane must not open where another leg is close either.
        for seed in range(5):
            for percent, mixed in ((100, False), (300, False), (100, True), (300, True)):
                with self.subTest(song=seed, percent=percent, mixed=mixed):
                    left, right, field = perimeter(songroute.frames(lively(seed), percent, mixed))
                    ring = np.vstack((left, right[::-1], left[:1]))
                    self.assertEqual(crossings(ring), 0)
                    self.assertGreaterEqual(field.min(), songroute.MIN_FIELD-1e-9)
                    self.assertLessEqual(field.max(), 12+1e-9)

    def test_runoff_is_as_wide_as_the_room_beside_the_road(self):
        rows = songroute.frames(song([1, 0, 2, 0, 2, 1, 1], 6.))
        deck = full_deck(rows)
        field = perimeter(rows)[2]
        centre = deck[:, 1]
        step = np.linalg.norm(np.diff(centre, axis=0), axis=1)
        yaw = np.unwrap(np.arctan2(np.diff(centre[:, 0]), -np.diff(centre[:, 2])))
        bend = np.r_[0., np.diff(yaw)/step[1:], 0.]
        tight = abs(bend) > 1/22
        self.assertTrue(tight.any())
        inside, outside = np.where(bend[tight, None] > 0, field[tight, ::-1], field[tight]).T
        # Inside a hairpin of 15 m radius nine metres are free, and the wall does not take all of them.
        self.assertGreater(inside.min(), 3)
        self.assertLess(inside.max(), 9)
        # Outside a car that slides wide has room before it hits the wall.
        self.assertGreater(outside.min(), 5)
        self.assertGreaterEqual(field.min(), 1.5)
        np.testing.assert_allclose(field[:100], 12)
        self.assertGreater((field > 11.9).mean(), .3)
        self.assertLess((abs(np.diff(field, axis=0))/step[:, None]).max(), .8)

    def test_the_road_narrows_behind_the_grid_and_mixed_lanes_add_a_third_one(self):
        analysis = tune(3)
        plain, mixed = (songroute.frames(analysis, 125, mixed) for mixed in (False, True))
        np.testing.assert_array_equal(plain[:, :4], mixed[:, :4])
        for rows in (plain, mixed):
            width = 2*np.linalg.norm(rows[:, 4:7], axis=1)
            np.testing.assert_allclose(width[[0, 5, -5, -1]], 12, atol=1e-3)
            self.assertAlmostEqual(width.min(), 8)
            self.assertLessEqual(width.max(), 12+1e-9)
            self.assertLess((abs(np.diff(width))/np.diff(rows[:, 0])).max(), .15)
        # The grid keeps its third lane to the pit exit, then drops it over 180 m.
        middle = slice(np.searchsorted(plain[:, 0], songpit.ACCESS_END+180.),
                       np.searchsorted(plain[:, 0], plain[-1, 0]-200.))
        self.assertAlmostEqual(2*np.linalg.norm(plain[middle, 4:7], axis=1).max(), 8)
        wide = np.linalg.norm(mixed[middle, 4:7], axis=1) > 5.99
        self.assertGreater(wide.mean(), .05)
        self.assertLess(wide.mean(), .7)
        # No third lane through a hairpin.
        bend = np.r_[0., abs(bends(mixed)[1]), 0.]
        self.assertLess(bend[middle][wide].max(), 1/40)

    def test_no_brief_extra_lane_before_a_tight_bend(self):
        # A long peak, interrupted by one tight bend. Just 50 m of the first fifth lane
        # would be full width after allowing for the two 180 m changes.
        d = np.arange(6001.)
        plan = np.column_stack((0*d, -d))
        curvature = np.zeros_like(d)
        curvature[1350:1451] = 1/27
        analysis = dict(duration=200., window_dt=1., energy=[.5]*200,
                        sections=[dict(start_t=t, mean_energy=e) for t, e in ((0, .6), (1000/30, .9),
                                                                            (150, .6), (190, .2))])
        half = songroute._half_widths(d, plan, 0*d, curvature, analysis, songcourse.Pace(analysis), 4, True)
        np.testing.assert_allclose(half[:1450], 8.)
        self.assertAlmostEqual(half[2500], 10.)

    def test_no_brief_two_lane_dip_between_the_gates(self):
        # On 900 m the tapers fit, but the two lanes between them would last only 360 m.
        for mixed in (False, True):
            rows = songroute.frames(song([1], 30., .5), 100, mixed, 2)
            np.testing.assert_allclose(np.linalg.norm(rows[:, 4:7], axis=1), 6.)

    def test_mixed_lanes_follow_the_parts_of_the_song_in_both_directions(self):
        # Straight on: a held melody. The parts differ by little, but they are ranked against each other.
        analysis = song([1]*12, 20.)
        analysis["notes"]["sections"] = [dict(start_t=60*i, mean_energy=e) for i, e in enumerate((.80, .70, .80, .75))]
        for lanes, expected in ((2, (3, 2, 3, 2)), (3, (4, 2, 4, 3)), (4, (5, 3, 5, 4))):
            with self.subTest(lanes=lanes):
                rows = songroute.frames(analysis, 125, True, lanes)
                middle = [songcourse.Pace(analysis, 125).metres(t) for t in (30, 90, 150, 210)]
                half = np.interp(middle, rows[:, 0], np.linalg.norm(rows[:, 4:7], axis=1))
                np.testing.assert_allclose(half/2, expected, atol=.01)

    def test_a_route_reads_nothing_but_the_one_measurement(self):
        analysis = tune(1)
        # What an import still carries for Circuit.
        plain = dict(analysis, energy=[.1]*50, window_dt=.05, bpm=171., sections=None)
        analysis["notes"].update(bpm=120., sections=[dict(start_t=0., mean_energy=.4), dict(start_t=90., mean_energy=.8)])
        plain["notes"] = analysis["notes"]
        np.testing.assert_array_equal(songroute.frames(plain, 125, True), songroute.frames(analysis, 125, True))

    def test_a_long_road_that_walled_itself_in_finds_a_way_out(self):
        # These songs lead the road into a pocket between its own legs. Going back only a few pieces laid it
        # into the same pocket for ever.
        tries, add = 0, songroute._Road.add
        def counted(road, *args):
            nonlocal tries
            tries += 1
            if tries > 20000:       # (a few seconds; most roads take under 200)
                self.fail("the road never reached its finish")
            return add(road, *args)
        for seed in range(6):
            with self.subTest(seed=seed), mock.patch.object(songroute._Road, "add", counted):
                tries = 0
                analysis, percent = tune(seed, 400.), (125, 500)[seed % 2]
                rows = songroute.frames(analysis, percent)
                length = songcourse.Pace(analysis, percent).metres(analysis["duration"])
                self.assertAlmostEqual(rows[-1, 0], length, delta=5)

    def test_length_follows_the_song_and_a_road_is_repeatable(self):
        analysis = tune(1)
        metres = (24+12*analysis["energy"]).sum()*STEP
        for percent in (100, 125, 500):
            rows = songroute.frames(analysis, percent)
            self.assertAlmostEqual(rows[-1, 0]/(metres*percent/100), 1, delta=.02)
        np.testing.assert_array_equal(rows, songroute.frames(analysis, 500))
        self.assertFalse(np.array_equal(rows[:500], songroute.frames(tune(2), 500)[:500]))
        # A two-second jingle still has a grid and a finish.
        short = songroute.frames(dict(energy=[1., 1.], duration=2, window_dt=1))
        self.assertAlmostEqual(short[-1, 0], 310.)
        # Without space for both 180 m changes, keep the three grid lanes to the finish.
        np.testing.assert_allclose(np.linalg.norm(short[:, 4:7], axis=1), 6.)


if __name__ == "__main__":
    unittest.main()
