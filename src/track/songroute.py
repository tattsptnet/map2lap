"""The song track's Route: a mountain road with a selectable elevation profile, steered by the melody.

There are no hairpins, bends or straights to choose from. Where the melody is high the road points to the right of
its way, where it is low to the left. How far and how fast it changes gives each bend its angle and radius."""
from collections import defaultdict
from dataclasses import dataclass
import math

import numpy as np

from app import songnotes
from track import songcourse, songpit
from track.songscenery import FIELD, SHOULDER_WIDTH

LANE = songcourse.ROUTE_LANE
# Half the least road at the grid and the finish: three lanes, also where the rest of the road has two.
GATE = 6.
# The first bend starts 60 m beyond the pit exit. A long grade blend can
# continue around that bend without moving the song's turns or its finish.
START, FINISH = songpit.ACCESS_END + 60., 100.
# The final 20 m stay at full grid width for the finish gate.
FINISH_WIDTH = 20.
# Shoulder and gravel that every road edge keeps, and the air between the walls of two legs.
VERGE, AIR = 3.3, .5
# The least gravel beyond a shoulder, where two legs of the road run side by side.
MIN_FIELD = VERGE-SHOULDER_WIDTH
# Share of the free room beside the road that becomes gravel. The rest separates the walls of two legs and leaves
# an island inside a hairpin, where nine metres are free and five are used.
FIELD_SHARE = .6
# Seconds between the samples of the melody.
STEP_S = .1
# The seconds over which the melody is averaged, about a bar: single notes would shake the road. This is at 125% length. A longer road
# has more metres for each note and follows the melody in finer detail, or its hairpins would become wide arcs.
BAR_S = 1.6
# Smaller changes of the melody (0 is bass, 1 cymbals and voices) leave the road straight.
LEAST = .05
# How far above or below its own middle a melody has to be to point the road fully across its way. Half of the
# scale is fixed and half is the song's own, so a calm song stays calmer than a lively one.
REACH = .14
# Fully across: two such legs meet in a hairpin of 190 degrees. Real ones turn by 136 to 218.
ACROSS = math.radians(95)
# Above one, the middle of the melody's range makes light bends and only its ends turn the road across. At 2.2 and a
# BAR_S of 1 the road turns 480 degrees a kilometre like the Transfăgărășan, which drives like a kart track.
SHARPNESS = 3.
# Metres of bend for each metre the melody takes to change. At 2 most bends are street corners, at 6 fast ones.
STRETCH = 6.
# Radians for each metre that the way turns on average: 60 degrees a kilometre. Real passes turn round by 190 to 240
# degrees over their length.
WANDER = math.radians(60)/1000
# The inner edge of the tightest bend, and the widest bend that still differs from a straight. The centreline of a
# two-lane hairpin has 15.2 m. A wider road turns in a wider one, or its inner lane would be too tight to drive.
MIN_INSIDE, MAX_RADIUS = 11.2, 300.
# Shares of a bend to try where the whole one would run into the road, its other direction included.
SHARES = (1., -1., .75, -.75, .5, -.5, .25, -.25, 0.)


@dataclass(frozen=True)
class Piece:
    """One straight or bend in plan: the heading change of each step, the length of a step and the gradient."""
    turn: np.ndarray
    step: float
    grade: float

    @property
    def length(self):
        return self.step*len(self.turn)


def _straight(metres, grade=0.):
    """A straight piece of road. Pure."""
    count = max(1, math.ceil(metres/2))
    return Piece(np.zeros(count), metres/count, grade)


def _bend(angle, radius, grade):
    """A bend by angle (right is positive) that eases in and out of radius. Pure."""
    # The steering wheel takes about a second to turn in: 12 m at a hairpin's 40 km/h, 25 m at 90 km/h.
    arc = abs(angle)*radius
    ease = min(float(np.interp(radius, [20., 100.], [12., 25.])), arc)
    metres = arc+ease
    # A chord of one metre stays within a centimetre of a 15 m radius, where two would show corners.
    count = math.ceil(metres/(1. if radius < 30. else 2.))
    at = (np.arange(count)+.5)*metres/count
    t = np.minimum(1., np.minimum(at, metres-at)/ease)
    shape = t*t*(3-2*t)
    return Piece(angle*shape/shape.sum(), metres/count, grade)


def _clearance(half):
    """The least radius and half the least distance between two legs of a road of half its width: that half, its
    verge and half the air. Pure."""
    return half+VERGE+AIR


def _inscribed(points, headings, others):
    """Radius of the largest circle beside each point that touches the road there and holds none of others,
    to the left and to the right of it. Pure.

    It is half the gap to a parallel road and the radius of the bend inside a bend. Strips narrower than this
    along a road neither fold nor reach each other."""
    delta = others[None]-points[:, None]
    right = delta[..., 0]*np.cos(headings)[:, None] + delta[..., 1]*np.sin(headings)[:, None]
    radius = (delta**2).sum(axis=2)/(2*np.maximum(abs(right), 1e-9))
    return np.stack([np.where(sign*right > 1e-6, radius, np.inf).min(axis=1) for sign in (-1, 1)], axis=1)


class _Cells:
    """Plan points sorted into square cells, to find those near a piece of road."""

    def __init__(self, size):
        self.size, self.cells = size, defaultdict(list)

    def keys(self, points):
        return list(map(tuple, np.floor(points/self.size).astype(int).tolist()))

    def near(self, points):
        """All points kept in the cells of points and around them: at least everything within one cell size."""
        keys = {(x+i, z+j) for x, z in set(self.keys(points)) for i in (-1, 0, 1) for j in (-1, 0, 1)}
        return np.array([p for key in sorted(keys) for p in self.cells.get(key, ())]).reshape(-1, 2)


class _Road:
    """The road laid so far, from the start gate at the origin towards -z."""

    def __init__(self, half):
        """half: half the width of the road between its gates."""
        self.room, self.gate_room = _clearance(half), _clearance(max(GATE, half))
        self.pieces, self.keys = [], []
        self.ends = [(0., 0., np.zeros(2))]     # distance, heading and point behind each piece
        self.cells = _Cells(2*self.gate_room)
        self._keep(_straight(START))

    @property
    def length(self):
        return self.ends[-1][0]

    @property
    def heading(self):
        return self.ends[-1][1]

    def _points(self, piece):
        """Plan points and headings of a piece continued from the end. Pure."""
        after = self.heading+np.cumsum(piece.turn)
        middle = after-piece.turn/2
        step = piece.step*np.column_stack((np.sin(middle), -np.cos(middle)))
        return self.ends[-1][2]+np.cumsum(step, axis=0), after

    def _clear(self, piece, room):
        """Whether a piece keeps room to both sides from the road so far and from itself. Pure."""
        points, headings = self._points(piece)
        # Garages and runoff can reach 60 m to the side. Leave room for the
        # returning road as well, along the entire approach and both pit mouths.
        x, z = points.T
        if ((abs(x) < 90) & (z > -songpit.ACCESS_END) & (z < songpit.APPROACH+60)).any():
            return False
        return bool(_inscribed(points, headings, np.vstack((self.cells.near(points), points))).min() >= room)

    def add(self, pieces, room=None):
        """Lay pieces if all of them stay clear, or none. room: to both sides, without it as much as the road needs."""
        for count, piece in enumerate(pieces):
            if not self._clear(piece, room or self.room):
                self.drop(count)
                return False
            self._keep(piece)
        return True

    def _keep(self, piece):
        points, headings = self._points(piece)
        keys = self.cells.keys(points)
        for key, point in zip(keys, points):
            self.cells.cells[key].append(point)
        self.keys.append(keys)
        self.pieces.append(piece)
        self.ends.append((self.length+piece.length, headings[-1], points[-1]))

    def drop(self, count):
        """Take the last count pieces away again, but never the straight behind the start."""
        for _ in range(min(count, len(self.pieces)-1)):
            self.pieces.pop()
            self.ends.pop()
            for key in reversed(self.keys.pop()):
                self.cells.cells[key].pop()


def _blurred(values, seconds):
    """values at every STEP_S averaged with a bell curve of that width, the ends repeated. Pure."""
    reach = int(3*seconds/STEP_S)
    window = np.exp(-.5*(np.arange(-reach, reach+1)*STEP_S/seconds)**2)
    return np.convolve(np.pad(values, reach, "edge"), window/window.sum(), "valid")


def _melody(notes, at, bar):
    """Height of the melody from 0 to 1 at the seconds at, averaged over bar seconds. None without notes. Pure."""
    height, weight = np.zeros(len(at)), np.zeros(len(at))
    for onset in notes.get("source_onsets") or ():
        if onset["source"] == "harmonic":
            i = min(len(at)-1, int(onset["t"]/STEP_S))
            height[i] += onset["strength"]*onset["band"]/2
            weight[i] += onset["strength"]
    if not weight.any():
        return None
    # In a long rest the height returns to the song's average.
    rest = .01
    return (_blurred(height, bar)+rest*height.sum()/weight.sum())/(_blurred(weight, bar)+rest)


def _turning_points(curve, least=LEAST):
    """Indices of the first value, of every high and low that differ by at least least, and of the last. Pure."""
    points, high, low, way = [0], 0, 0, 0
    for i, value in enumerate(curve):
        high, low = i if value > curve[high] else high, i if value < curve[low] else low
        if way >= 0 and curve[high]-value >= least:
            points.append(high)
            way, high, low = -1, i, i
        elif way <= 0 and value-curve[low] >= least:
            points.append(low)
            way, high, low = 1, i, i
    return np.unique([*points, len(curve)-1])


@dataclass(frozen=True)
class Swing:
    """The road of one rise or fall of the melody: its metres, the heading behind it, the metres in which most of
    the change happens, where their middle lies (0 to 1) and the gradient."""
    metres: float
    heading: float
    change: float
    middle: float
    grade: float


def _grades(notes, at, points):
    """Gradient between the turning points: steep where the song is quiet, more so with bass, and downhill where
    it calms down. Pure."""
    def curve(values):
        return np.interp(at, np.arange(len(values))*notes["window_dt"], values)
    energy = curve(notes["energy"])
    bands = [curve(band) for band in notes["band_energy"]]
    bass = _blurred(bands[0]/(sum(bands)+.05), 2.)
    loud, trend = _blurred(energy, 1.5), _blurred(energy, 4.)
    result = []
    for i, j in zip(points, points[1:]):
        level, change = loud[i:j+1].mean(), trend[j]-trend[i]
        if change < -.12 and level < .75:
            result.append(max(-.04, .04*change/.3))
        else:
            result.append(min(.10, .012+.088*(1-level)**.8*(.45+1.1*bass[i:j+1].mean())))
    return result


def _swings(analysis, song, target, length_percent, detail):
    """The rises and falls of a song's melody as road between the start and the finish straight. Pure.

    A song without melody notes is steered by its loudness."""
    if target <= START+FINISH:
        return []  # On a short clip the two straights overlap.
    at = np.arange(0., song.duration+STEP_S, STEP_S)
    loudness = np.interp(at, song.time[:-1], song.energy)
    notes = analysis.get("notes") or {}
    # Vary the melody window independently of the metres per second.
    bar = BAR_S*125/length_percent/detail
    # On smooth stages even a full swing turns less. On technical stages bring out the smaller
    # swings without pushing a hairpin beyond the same maximum heading.
    span = ACROSS*min(1., detail)
    sharpness = SHARPNESS/max(1., detail)
    curve = _melody(notes, at, bar)
    if curve is None:
        curve = _blurred(loudness, bar)
    if not notes.get("band_energy"):
        notes = dict(window_dt=STEP_S, energy=loudness, band_energy=[loudness]*3)
    points = _turning_points(curve)
    # Twenty bars decide what is high and low: a whole part higher than the last one is a new way, not a bend.
    part = _blurred(curve, 10*bar)
    height = curve-part
    reach = (REACH+np.percentile(abs(height[points]), 90))/2
    # A part that is higher than most of the song keeps turning the way to the right, a lower one to the left.
    drift = part-part.mean()
    metres = np.gradient(np.interp(at, song.time, song.station))
    way = np.cumsum(drift/max(.02, np.abs(drift).mean())*metres)*WANDER
    swings = []
    for i, j, grade in zip(points, points[1:], _grades(notes, at, points)):
        begin, end = np.clip([song.metres(at[i]), song.metres(at[j])], START, target-FINISH)
        if end-begin < 3:
            continue
        done = abs(curve[i:j+1]-curve[i])/max(1e-9, abs(curve[j]-curve[i]))
        a, b = i+np.argmax(done >= .3), i+np.argmax(done >= .7)
        across = span*np.sign(height[j])*min(1., abs(height[j]/reach)**sharpness)
        swings.append(Swing(float(end-begin), float(way[j]+across), max(5., float(song.metres(at[b])-song.metres(at[a]))),
                            float(((a+b)/2-i)/(j-i)), float(grade)))
    return swings


def _swing_pieces(swing, heading, share, tightest):
    """Pieces of a swing from a heading, with a share of its bend. tightest: the least radius. Pure.

    One rule for every bend: the same metres of change are a wide radius for a light bend and the least one for a
    road that turns round."""
    angle = (swing.heading-heading)*share
    if abs(angle) < math.radians(4):
        return [_straight(swing.metres, swing.grade)]
    room = swing.metres-25
    radius = float(np.clip(tightest+STRETCH*swing.change*(1/abs(angle)-1/math.pi), tightest, MAX_RADIUS))
    radius = max(tightest, min(radius, room/abs(angle)))
    angle = math.copysign(min(abs(angle), max(0., room/radius)), angle)
    if abs(angle) < math.radians(4):
        return [_straight(swing.metres, swing.grade)]
    # A road is flatter in a hairpin itself, its inside is steeper than the centreline.
    bend = _bend(angle, radius, swing.grade*float(np.interp(radius, [20., 40.], [.6, 1.])))
    rest = swing.metres-bend.length
    before = float(np.clip(swing.metres*swing.middle-bend.length/2, 0, rest))
    return [piece for piece in (_straight(before, swing.grade) if before > 1 else None, bend,
                                _straight(rest-before, swing.grade) if rest-before > 1 else None) if piece]


def _lay(swings, target, half, rng):
    """Pieces of a road of target metres and half its width along swings that keeps clear of itself, its approach and
    its runout."""
    road, laid = _Road(half), []
    shares, tried = [SHARES]*len(swings), [0]*len(swings)
    furthest, pockets, wind = 0, 0, 1.
    detours = np.zeros(len(swings))      # radians that each swing points off the song's way to get round the road
    while True:
        i = len(laid)
        if i == len(swings):
            # The wide finish and the cars braking behind it need more room than the road.
            if road.add([_straight(target-road.length), _straight(songpit.RUNOUT)], road.gate_room):
                road.drop(1)
                return road.pieces
        else:
            while tried[i] < len(SHARES):
                pieces = _swing_pieces(swings[i], road.heading-detours[i], wind*shares[i][tried[i]], MIN_INSIDE+half)
                if road.add(pieces):
                    break
                tried[i] += 1
            if tried[i] < len(SHARES):
                laid.append(len(pieces))
                if i+1 < len(swings):
                    tried[i+1] = 0
                if i >= furthest:
                    furthest, pockets = i+1, 0
                continue
        # Boxed in. A pocket between earlier legs can be kilometres deep, so go back further each time without any
        # progress, in the end to the start. From there the road winds less: a straight one always gets through.
        pockets += 1
        for _ in range(min(len(laid), math.ceil(1.3**pockets))):
            road.drop(laid.pop())
        i = len(laid)
        tried[i] += 1
        if i == 0:
            furthest, pockets, wind = 0, 0, .95*wind
        if pockets > 1:
            detours[i:] += rng.uniform(-1.5, 1.5)
        if pockets > 3 or wind < 1:
            # The same tries would end in the same pocket.
            for k in range(i, len(swings)):
                if rng.random() < .25:
                    shares[k] = tuple(rng.permutation(SHARES))
        if tried[i] >= len(SHARES):
            shares[i], tried[i] = tuple(rng.permutation(SHARES)), 0


def _room(plan, heading, half):
    """Metres to the left and right of each row of a road that belong to no other part of it: see _inscribed.
    half: half the road where it is widest. Pure."""
    cells = _Cells(2*(half+SHOULDER_WIDTH+FIELD+AIR))
    for key, point in zip(cells.keys(plan), plan):
        cells.cells[key].append(point)
    return np.concatenate([_inscribed(plan[i:i+32], heading[i:i+32], cells.near(plan[i:i+32]))
                           for i in range(0, len(plan), 32)])


def measured(analysis):
    """The analysis of a song with everything GodoSurf's way of measuring found in it. Pure.

    An import also carries a plainer loudness and tempo, which Circuit reads. A Route takes its
    metres, its parts and its melody from the same measurement."""
    return {**analysis, **(analysis.get("notes") or {})}


def _lane_changes(analysis, song):
    """(start, end, lanes more or fewer than usual) of each part of the song, in seconds. Pure.

    As GodoSurf's "spread" lanes: the parts are ranked against each other in three steps, so a song that is loud
    throughout still changes. Parts of the same energy get the same road."""
    parts = analysis.get("sections") or songnotes.sections(song.energy, song.dt)
    energy = np.array([part["mean_energy"] for part in parts])
    levels = np.unique(energy)
    if len(levels) < 2:
        return []
    steps = np.searchsorted(np.quantile(levels, [1/3, 2/3]), energy)-1
    starts = [part["start_t"] for part in parts]
    return list(zip(starts, [*starts[1:], song.duration], steps))


def _half_widths(distance, plan, heading, curvature, analysis, song, lanes, mixed_lanes):
    """Half the road at each row: its lanes and at least three of them at both gates. Mixed lanes has one more in the
    loudest parts of the song and one less, but never below two, in the quietest. Pure."""
    half, extra = lanes*LANE/2, LANE/2
    taper = songcourse.LANE_TAPER
    hold = songcourse.lane_hold(distance, "route")
    finish = distance[-1]-FINISH_WIDTH
    # The two lanes between the gate tapers need the same steady stretch as a musical change.
    if half < GATE and finish-songpit.ACCESS_END < 2*taper+hold:
        return np.full_like(distance, GATE)
    wide = np.zeros(len(distance))
    if mixed_lanes:
        for start, end, change in _lane_changes(analysis, song):
            lo, hi = np.searchsorted(distance, [song.metres(start), song.metres(end)])
            wide[lo:hi] = extra*max(change, 2-lanes)
        # No lane more through tight bends, where it would not be wide enough for its cars, and beside
        # another leg, which leaves no room for it.
        room = _room(plan, heading, half+extra).min(axis=1)
        tight = distance[(abs(curvature) > 1/45) | (room < _clearance(half+extra)+AIR)]
        if len(tight):
            near = np.searchsorted(tight, distance)
            gap = np.minimum(abs(distance-tight[np.minimum(near, len(tight)-1)]), abs(distance-tight[np.maximum(near-1, 0)]))
            # Keep the whole taper out of the last 30 m before a tight spot.
            near_tight = gap < 30+taper/2
            wide[near_tight] = np.minimum(wide[near_tight], 0.)
        # Leave the full hold after the grid merge and before the finish opens back up.
        margin = 1.5*taper+hold if half < GATE else taper/2
        wide[(distance < songpit.ACCESS_END+margin) | (distance > finish-margin)] = 0.
        wide = songcourse.spaced_lanes(distance, wide, taper, hold)
    gate = (distance < songpit.ACCESS_END+taper/2) | (distance > finish-taper/2)
    wide[gate] = max(0., GATE-half)
    return half+songcourse.smooth(distance, wide, taper/2)


PROFILES = ("mountain", "downhill", "alpine", "extreme")


def _alternating_grades(distance, grade, song, start, end, peak):
    """Alternate the melody's grades between start and end, with one pass per sixteen bars. Pure."""
    # Match Pace.metres on recordings with fewer energy windows than audio.
    seconds = song.seconds(distance) + np.maximum(0., distance-song.station[-1])/song.pace[-1]
    first, last = np.interp([start, end], distance, seconds)
    # Fit whole pairs between the gates so even a held note gets both sides.
    pairs = max(1, round((last-first)/(16*song.bar)))
    phase = (seconds-first)*pairs/(last-first)
    climb = (phase % 1 < .5) & (seconds < last)
    return np.where(climb, 1., -1.) * abs(grade) * (peak/.10)


def _profile(distance, grade, song, profile):
    """Blend the song's grades along plan metres, keeping both timing gates level. Pure."""
    # A Hann blend's peak change of grade per metre is at most the grade
    # swing divided by its reach. A 600 m vertical radius limits unloading
    # to about a third of gravity at 160 km/h on a straight crest.
    peak = {"mountain": .16, "downhill": .12, "alpine": .12, "extreme": .18}[profile]
    swing = peak + (.04 if profile in ("mountain", "downhill") else peak)
    needed = math.ceil(600*swing)
    # Leave room for three transitions (start, reversal, finish) on short
    # clips. Reduce the grades when there are too few metres for full relief.
    reach = min(needed, int((distance[-1]-songpit.ACCESS_END-FINISH_WIDTH)/6))
    # Allow one extra two-metre sample for interpolation at each gate.
    start = max(START, songpit.ACCESS_END+reach+2)
    end = distance[-1]-max(FINISH, FINISH_WIDTH+reach+2)
    if end <= start:
        return np.zeros_like(grade)
    grade = np.where((distance >= start) & (distance <= end), grade, 0.)
    if profile == "mountain":
        # The shared musical grades reach +10% and -4%. Only amplify
        # climbs, preserving the short descents as the volume falls.
        grade = np.where(grade > 0, grade*(peak/.10), grade)
    elif profile == "downhill":
        # Reverse the mountain, keeping short counter-climbs. A fade-out can
        # fill the whole stage with descending music, so check the net drop.
        grade = np.minimum(.04, -grade*(peak/.10))
        if np.trapezoid(grade, distance) >= 0:
            grade = -abs(grade)
    else:
        grade = _alternating_grades(distance, grade, song, start, end, peak)
    return songcourse.smooth(distance, grade*(reach/needed), reach)


def frames(analysis, length_percent=125, mixed_lanes=False, lanes=2, *, profile="mountain", curviness=100):
    """Ride frames of a song's Route. length_percent: scales the metres each second of the song gets.
    lanes: of the road between its gates. curviness: how closely to follow the melody. Pure."""
    if profile not in PROFILES:
        raise ValueError("Choose a supported Route elevation profile")
    detail = songcourse.steering_detail(curviness)
    analysis = measured(analysis)
    song = songcourse.Pace(analysis, length_percent)
    # A jingle still needs the pit exit and a level finish with room for the timing gates.
    target = max(310., song.metres(song.duration))
    swings = _swings(analysis, song, target, length_percent, detail)
    pieces = _lay(swings, target, lanes*LANE/2, song.rng())
    turn = np.concatenate([p.turn for p in pieces])
    step = np.concatenate([np.full(len(p.turn), p.step) for p in pieces])
    grade = np.concatenate([np.full(len(p.turn), p.grade) for p in pieces])
    distance = np.r_[0., np.cumsum(step)]
    heading = np.r_[0., np.cumsum(turn)]
    middle = (heading[:-1]+heading[1:])/2
    grade = _profile(distance, np.interp(distance, distance[1:]-step/2, grade), song, profile)
    rise = np.r_[0., np.cumsum(step*(grade[:-1]+grade[1:])/2)]
    centre = np.column_stack((np.r_[0., np.cumsum(step*np.sin(middle))], rise, np.r_[0., np.cumsum(-step*np.cos(middle))]))
    curvature = np.gradient(heading, distance)
    # Six degrees at most: a steeper bank slides slow cars into the inside of a hairpin. Fast bends lean too, 3.4
    # degrees at 200 m radius, and the road rolls into it over 35 m to both sides.
    bank = songcourse.smooth(distance, np.clip(-12*curvature, -.105, .105), 35)
    half = _half_widths(distance, centre[:, [0, 2]], heading, curvature, analysis, song, lanes, mixed_lanes)
    return np.column_stack((distance, centre, songcourse.banked_axes(heading, grade, bank, half)))


def fields(centre, edge):
    """Metres of gravel beyond the left and right shoulder of each deck row: as many as the room there allows,
    which is less inside a tight bend and beside another part of the road. Pure."""
    plan = centre[:, [0, 2]]
    along = np.gradient(plan, axis=0)
    heading = np.unwrap(np.arctan2(along[:, 0], -along[:, 1]))
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(plan, axis=0), axis=1))]
    half = np.linalg.norm(edge, axis=1)
    free = _room(plan, heading, half.max())-(half+SHOULDER_WIDTH+AIR)[:, None]
    field = np.clip(FIELD_SHARE*free, MIN_FIELD, FIELD)
    return np.column_stack([_ease(distance, side) for side in field.T])


def _ease(distance, field, reach=20):
    """A smooth field that is nowhere wider than the given one. Pure."""
    # The average of minima over the same reach stays below every value it passes.
    even = np.arange(0., distance[-1]+1.)
    level = np.minimum(np.interp(even, distance, field), np.interp(even+1, distance, field))
    padded = np.pad(level, 2*reach, "edge")
    least = np.lib.stride_tricks.sliding_window_view(padded, 2*reach+1).min(axis=1)
    window = np.hanning(2*reach+1)
    return np.interp(distance, even, np.convolve(least, window/window.sum(), "valid"))
