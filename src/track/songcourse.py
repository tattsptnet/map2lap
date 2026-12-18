"""Shared musical timing, banked road axes and changes of lane count."""
import hashlib
import math

import numpy as np


# About 6.5 seconds to merge at 100 km/h.
LANE_TAPER = 180.
# Metres per lane measured across the bank.
ROUTE_LANE = 4.
CIRCUIT_LANE = 5.


def curviness_percent(value):
    """Validate a layout's Curviness slider, including requests from older clients. Pure."""
    if value is None:
        return 100
    if type(value) is not int or not 50 <= value <= 150:
        raise ValueError("Choose a whole curviness percentage from 50% to 150%")
    return value


def steering_detail(curviness):
    """Sensitivity to the melody or beat at the chosen Curviness percentage. Pure."""
    # Limit the change in musical detail to 35% either way. More short phrases can run
    # out of steering room and force the solver to drop whole turns on busy recordings.
    return 1 + .35*(curviness_percent(curviness)-100)/50


class Pace:
    """A song's clamped energy and how far the road gets with it: 24 m a second when silent, 36 m at full energy.

    length_percent: scales those metres. At 100% a song lasts about one lap of a circuit."""

    def __init__(self, analysis, length_percent=100):
        energy = np.asarray(analysis["energy"], dtype=float)
        self.dt, self.duration = float(analysis["window_dt"]), float(analysis["duration"])
        if (energy.ndim != 1 or not energy.size or not np.isfinite(energy).all() or not math.isfinite(self.dt)
                or self.dt <= 0 or not math.isfinite(self.duration) or not 0 < self.duration <= 900):
            raise ValueError("Expected finite energy windows for a song up to 15 minutes long")
        self.energy = np.clip(energy, 0, 1)
        bpm = float(analysis.get("bpm") or 120)
        if not math.isfinite(bpm):
            raise ValueError("Song tempo must be finite")
        self.bar = 4*60/np.clip(bpm, 55, 205)
        self.pace = (24 + 12 * self.energy) * (length_percent/100)
        self.time = np.arange(energy.size + 1) * self.dt
        self.station = np.r_[0., np.cumsum(self.pace * self.dt)]

    def metres(self, t):
        """Distance along the road at second t of the song. Pure."""
        return np.interp(t, self.time, self.station) + max(0., t-self.time[-1])*self.pace[-1]

    def seconds(self, station):
        """Second of the song at a distance along the road. Pure."""
        return np.interp(station, self.station, self.time)

    def rng(self):
        """Dice that fall the same way at every build of this recording. Pure."""
        # Sample the arrangement in bars. Two recordings with the same BPM and loudness
        # can have different breaks and accents.
        levels = np.interp(np.arange(0., self.duration, self.bar/2), self.time[:-1], self.energy)
        signature = np.rint(levels*31).astype(np.uint8).tobytes()
        return np.random.default_rng(int.from_bytes(hashlib.blake2s(signature, digest_size=8).digest(), "little"))


def phrases(analysis, energy, dt, duration, bar):
    """Time intervals and mean energy from catalogue sections or sustained changes in imported audio. Pure."""
    authored = analysis.get("sections") or []
    starts = {0.: None}
    for section in authored:
        t = float(section["start_t"])
        if 0 <= t < duration:
            starts[t] = section.get("mean_energy")
    if len(starts) == 1 and not authored:
        # Compare four bars on either side of each bar line. An isolated drum hit cannot
        # start a new section; sustained changes of roughly a fifth of the envelope can.
        boundaries = np.arange(4*bar, duration-4*bar, bar)
        times = np.arange(len(energy)+1)*dt
        integral = np.r_[0., np.cumsum(energy)*dt]
        before, here, after = [np.interp(boundaries+shift, times, integral)
                               for shift in (-4*bar, 0., 4*bar)]
        change = abs(after-2*here+before)/(4*bar)
        for i in np.argsort(-change, kind="stable"):
            if change[i] < .16:
                break
            if all(abs(boundaries[i]-t) >= 4*bar for t in starts):
                starts[float(boundaries[i])] = None
    bounds = sorted(starts) + [duration]
    for begin, end in zip(bounds, bounds[1:]):
        lo = min(int(begin/dt), len(energy)-1)
        level = starts[begin]
        if level is None:
            level = energy[lo:max(lo+1, math.ceil(end/dt))].mean()
        yield begin, end, float(np.clip(level, 0, 1))


def banked_axes(heading, grade, bank, half_width):
    """Right half-width and up axes of a road from its heading, gradient and bank at each row. Pure."""
    forward = np.column_stack((np.sin(heading), grade, -np.cos(heading)))
    forward /= np.linalg.norm(forward, axis=1)[:, None]
    right = np.column_stack((np.cos(heading), np.zeros_like(heading), np.sin(heading)))
    upright = np.cross(right, forward)
    right = right * np.cos(bank)[:, None] + upright * np.sin(bank)[:, None]
    up = np.cross(right, forward)
    return np.column_stack((np.reshape(half_width, (-1, 1))*right, up))


def lane_split(width, usual):
    """Split successive widths in lanes around the direction divider for the usual lane count. Pure."""
    # Odd counts give the spare lane to the driver. Only the outside lanes
    # change, so through traffic never has to cross the double line.
    change = width-usual
    left = usual//2 + (np.maximum(change, 0.) if usual % 2 else np.minimum(change, 0.))
    # A direct two-lane change opens both sides together. Switching sides
    # halfway would kink the through lanes at the steepest part of the taper.
    # Ignore sub-millimetre noise from measuring the banked deck.
    moving = abs(np.diff(width)) > 1e-6
    for a, b in np.flatnonzero(np.diff(np.r_[False, moving, False])).reshape(-1, 2):
        start, end = round(width[a]), round(width[b])
        if abs(end-start) == 2:
            left[a:b+1] = start//2 + (width[a:b+1]-start)/2
    return left, width-left


def lane_changes(analysis, song):
    """(start, end, lanes more or fewer than usual) of each phrase, in seconds of the Pace song. Pure."""
    quiet = float(np.clip(np.quantile(song.energy, .30), .40, .55))
    hot = float(np.clip(np.quantile(song.energy, .70), .70, .78))
    baked = {s["start_t"]: s["wide_lanes"] for s in (analysis.get("sections") or []) if "wide_lanes" in s}
    for start, end, power in phrases(analysis, song.energy, song.dt, song.duration, song.bar):
        yield start, end, 1. if baked.get(start, power >= hot) else (-1. if power <= quiet+1e-8 else 0.)


def smooth(distance, values, reach):
    """values averaged over reach metres to both sides with a Hann window, on rows of uneven spacing. Pure."""
    even = np.arange(distance[0]-reach, distance[-1]+reach+1.)
    window = np.hanning(2*int(reach)+1)
    level = np.convolve(np.interp(even, distance, values), window/window.sum(), "same")
    return np.interp(distance, even, level)


def lane_hold(distance, kind):
    """Metres to reserve for twenty seconds of steady width at the layout's reference speed. Pure."""
    # Stage length scales the song, not the car. A faster driver covers this distance sooner.
    kmh = {"route": 100, "circuit": 150}[kind]
    # A step interpolates across one row. After smoothing, the first fully level row at
    # either end can be another row in from the continuous limit.
    return 20*kmh/3.6 + 3*np.diff(distance).max()


def spaced_lanes(distance, change, taper, hold):
    """Signed lane changes along distance, with hold metres of steady width between tapers. Pure.

    Both ends are already at the usual width. Never fill a short gap with an extra lane:
    it may be a tight bend or the space needed by another leg of a Route.
    """
    # Each step is the centre of a taper, so half of each neighbouring taper eats into the hold.
    separation = taper+hold
    edges = np.flatnonzero(np.diff(change))+1
    kept = np.zeros_like(change)
    previous = None
    for start, stop in zip(edges, edges[1:]):
        if not change[start]:
            continue
        # Two adjacent sections of opposite sign share a single continuous taper.
        if previous is not None and start != previous:
            start = max(start, np.searchsorted(distance, distance[previous]+separation))
        if start >= stop or distance[stop]-distance[start] < separation:
            continue
        kept[start:stop] = change[start]
        previous = stop
    return kept


def mixed_frames(rows, analysis, lanes=3):
    """Fit the song's lane changes to the completed banked lap of that many lanes, including its seam. Pure."""
    distance = rows[:, 0]
    song = Pace(analysis)
    scale = distance[-1]/song.metres(song.duration)
    change = np.zeros(len(distance))
    for start, end, more in lane_changes(analysis, song):
        lo, hi = np.searchsorted(distance, [scale*song.metres(start), scale*song.metres(end)])
        change[lo:hi] = max(more, 2-lanes)      # (a single lane leaves no room to overtake)
    # Keep both pit mouths straight-sided and half the hold on each side of the timing line.
    from track import songpit
    taper = LANE_TAPER
    hold = lane_hold(distance, "circuit")
    margin = max(songpit.ACCESS_END, hold/2)+taper/2
    change[(distance < margin) | (distance > distance[-1]-margin)] = 0.
    change = spaced_lanes(distance, change, taper, hold)
    blend = smooth(distance, change, taper/2)
    half_width = CIRCUIT_LANE/2*(lanes+blend)
    mixed = rows.copy()
    side = mixed[:, 4:7]
    side *= (half_width/np.linalg.norm(side, axis=1))[:, None]
    return mixed
