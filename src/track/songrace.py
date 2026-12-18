"""Music Circuit. Keep each accent at its song metre while fitting a closed lap."""
import numpy as np

from track import songcourse, songpit


# Leave both 160 m pit accesses straight. Two reversing bends of radius 36 m,
# including their steering ramps, need about 340 m more than the two straights.
MIN_LAP = 1000.
# Seven lanes take 17.5 m per side, shoulder and runoff another 13.8. A 36 m
# centre radius keeps the inner edge moving forward even through a hairpin.
RADIUS = 36.
PIT = songpit.ACCESS_END + 4.  # two deck rows for centred tangents at the mouths


def _accents(analysis, song, *, detail=False):
    """Time, spectral balance, prominence and duration of bar or beat accents. Pure."""
    notes = analysis.get("notes") or analysis
    # Compare neighbouring bars, retaining the actual onset time inside each.
    beats = np.asarray(notes.get("beat_times", []))
    step = 1 if detail else 4
    bars = beats[::step] if len(beats) > 4 else np.arange(0., song.duration, song.bar*step/4)
    bars = np.unique(np.r_[0., bars[(bars > 0) & (bars < song.duration)], song.duration])
    count = len(bars)-1
    strength = np.zeros(count)
    stamp = bars[:-1].copy()
    tone = np.zeros(count)
    onsets = notes.get("source_onsets") or ()
    if onsets:
        t = np.array([o["t"] for o in onsets])
        power = np.array([o["strength"] for o in onsets])
        band = np.array([o["band"] for o in onsets], float)
        index = np.clip(np.searchsorted(bars, t, side="right")-1, 0, count-1)
        # Repeated drum patterns carry the beat. A change in the balance of
        # low and high notes determines which way the road points after it.
        total = np.bincount(index, power, minlength=count)
        weighted = np.bincount(index, power*band, minlength=count)
        tone = np.divide(weighted, total, out=tone, where=total > 0)
        np.maximum.at(strength, index, power)
        best = power == strength[index]
        stamp[index[best]] = t[best]
        # A silent beat after a hit is not another note. Keep the broader
        # contrast of a whole bar going quiet in the main phrase.
        delta = np.diff(total, prepend=0.)
        strength += np.maximum(delta, 0.) if detail else abs(delta)
    # A rest or a sustained change also has an exact start, even without notes.
    change = np.diff(song.energy, prepend=song.energy[0])
    idx = np.clip(np.searchsorted(bars, song.time[:-1], side="right")-1, 0, count-1)
    jump = np.zeros(count)
    np.maximum.at(jump, idx, abs(change))
    edge = (abs(change) == jump[idx]) & (jump[idx] > 0)
    when = stamp.copy()
    when[idx[edge]] = song.time[:-1][edge]
    strength /= max(strength.max(), 1e-12)
    jump /= max(jump.max(), 1e-12)
    stamp = np.where(jump > strength, when, stamp)
    power = strength+jump
    # Give a section boundary the strongest beat in its bar. Retain isolated accents
    # even on sparse recordings where all notes have exactly the same weight.
    for section in notes.get("sections") or analysis.get("sections") or ():
        t = section["start_t"]
        if 0 < t < song.duration:
            i = np.searchsorted(bars, t, side="right")-1
            stamp[i], power[i] = t, max(1., power.max())
    active = power > 0
    if not active.any():
        return np.empty((0, 4))
    if not onsets or not np.ptp(tone[active]):
        tone = np.interp(stamp, song.time[:-1], song.energy)
    peak = (power >= np.r_[0., power[:-1]]) & (power >= np.r_[power[1:], 0.])
    take = peak & (power >= np.median(power)) & (power > 0)
    return np.column_stack((stamp[take], tone[take], power[take]/power.max(), np.diff(bars)[take]))


def _details(analysis, song, length, primary, room, detail):
    """Thin bar accents or add distinct beat peaks to fit the requested detail. Pure."""
    end = song.metres(song.duration)
    stretch = length/max(MIN_LAP, end)
    # Keep the original density of accents per kilometre where the music
    # supplies enough beats. The pit minimum alone adds no extra accents.
    count = round(len(primary)*(stretch*detail-1))
    if count < 0:
        # Keep accents throughout the lap even when every beat is equally strong.
        # Fewer than three leave the solver no freedom to close a musical outline.
        groups = np.array_split(primary, min(len(primary), max(3, len(primary)+count)))
        return np.array([group[group[:, 2].argmax()] for group in groups])
    if count == 0:
        return primary
    beats = _accents(analysis, song, detail=True)
    at = np.interp(beats[:, 0], song.time, song.station)*(length/end)
    gap = np.minimum(at-PIT, length-PIT-at)
    for t in primary[:, 0]:
        gap = np.minimum(gap, abs(at-song.metres(t)*(length/end)))
    # Prefer strong beats in longer gaps. Each one splits the available
    # approach, keeping neighbouring notes out of the same turn.
    extra = []
    for _ in range(count):
        if not np.any(gap >= room):
            break
        i = np.argmax(np.where(gap >= room, beats[:, 2]*gap, 0.))
        extra.append(i)
        gap = np.minimum(gap, abs(at-at[i]))
    accents = np.vstack((primary, beats[extra]))
    return accents[np.argsort(accents[:, 0])]


def _plan(analysis, song, length, detail=1.):
    """Apex metres, musical heading deviations and arc lengths. Pure."""
    primary = _accents(analysis, song)
    scale = length/song.metres(song.duration)
    # At full lock an eased quarter turn needs 85 m.
    # Where two notes fight for the same asphalt, keep the stronger one.
    room = 1.5*RADIUS*np.pi/2
    times, tone, power, bar = _details(analysis, song, length, primary, room, detail).T
    stations = np.array([song.metres(t)*scale for t in times])
    keep = []
    for i in np.argsort(-power, kind="stable"):
        at = stations[i]
        if PIT+room/2 < at < length-PIT-room/2 and all(abs(at-stations[j]) >= room for j in keep):
            keep.append(i)
    keep.sort()
    at = stations[keep]
    if not len(at):
        return at, at, at
    # Compare each accent with both its predecessor and the whole recording.
    # This keeps a sustained run of high notes from becoming a slalom.
    # Relative pitch chooses the exit direction within the forward half-plane.
    # A complete swing from bass to treble can therefore ask for a hairpin.
    pitch = tone[keep]
    contrast = pitch - (pitch.mean()+np.roll(pitch, 1))/2
    lean = np.pi/2*np.tanh(contrast/max(abs(contrast).mean(), 1e-12))
    # A bar each side of the accent gives the entry and exit. Strong attacks
    # shorten them relative to the typical emphasis in this recording.
    attack = np.array([song.metres(t+b)-song.metres(max(0., t-b)) for t, b in zip(times[keep], bar[keep])])
    span = attack*scale*(1+np.median(power[keep]))/(1+power[keep])
    return at, lean*detail, span


def _room(apex, length):
    """Room on each side of an accent, shared at the midpoint between two notes. Pure."""
    half = np.diff(apex)/2
    return np.column_stack((np.r_[apex[0]-PIT, half], np.r_[half, length-PIT-apex[-1]]))


def _corrections(apex, lean, span, length):
    """Additional turning room when musical accents alone cannot close the lap. Pure."""
    # A chord of more than half the lap cannot return. Divide long gaps
    # into quadrant arcs so the return can turn in both horizontal axes.
    extra = []
    for begin, gap in zip(np.r_[0., apex], np.diff(np.r_[0., apex, length])):
        parts = int(np.ceil(4*gap/length))
        extra.extend(begin+gap*np.arange(1, parts)/parts)
    extra = [s for s in extra if PIT < s < length-PIT]
    idx = np.argsort(np.r_[apex, extra])
    return np.r_[apex, extra][idx], np.r_[lean, np.zeros(len(extra))][idx], np.r_[span, np.full(len(extra), length)][idx]


def _phrasing(song, apex, length):
    """Intervals carried by sustained energy above this recording's own level. Pure."""
    # Compare integrated energy per second, independent of how much road
    # a loud bar gets. Very short clips can have a stretched distance scale.
    end = song.metres(song.duration)
    times = song.seconds(apex*end/length)
    total = np.r_[0., np.cumsum(song.energy)*song.dt]
    mean = np.interp(song.duration, song.time, total)/song.duration
    excess = np.interp(times, song.time, total)-mean*times
    return np.diff(excess) > 1e-10


def _steering(mid, apex, span, links):
    """Heading contributions of both adjacent apexes at each chord midpoint. Pure."""
    # Each peak has unit curvature before scaling. Integrate both sides
    # separately so a long approach and a short exit share one apex radius.
    area = span*2/3
    if links is None:
        links = np.zeros(len(apex)-1, bool)
    gap = np.diff(apex)
    # Between linked apexes interpolate curvature with squared smoothstep
    # weights. Opposite signs cross zero once. Equal signs keep a gentler
    # bend between the two peaks. Each weight integrates to 13/35.
    area[:-1, 1][links] = area[1:, 0][links] = gap[links]*13/35
    width = area.sum(axis=1)
    after = np.searchsorted(apex, mid)
    prev = np.maximum(0, after-1)
    following = np.minimum(after, len(apex)-1)
    joined = np.r_[False, links, False][after]

    def tail(index, side):
        # Unlinked notes ease to a straight with zero steering rate.
        # Integrate (1-u²)²(1+7u²/4) from distance u to the tangent.
        offset = abs(mid-apex[index])
        u = np.minimum(1., offset/span[index, side])
        u2 = u*u
        weight = area[index, side]*(1-u*(1.5+u2*(-.125+u2*(-.75+.375*u2))))
        # On a link both notes act throughout the interval. Integrate
        # smoothstep(t)² from zero to the fraction left to the other note.
        spacing = (apex[following]-apex[prev])[joined]
        t = 1-offset[joined]/spacing
        weight[joined] = spacing*t**5*(9/5+t*(-2+4*t/7))
        return weight/width[index]

    outgoing = np.where(after > 0, tail(prev, 1), 0.)
    incoming = np.where(after < len(apex), tail(following, 0), 0.)
    return width, after, prev, following, outgoing, incoming


def _close(distance, step, apex, lean, span, links=None):
    """Fit signed turn angles to one revolution and zero end displacement. Pure."""
    length = distance[-1]
    mid = (distance[:-1]+distance[1:])/2
    width, after, prev, following, outgoing, incoming = _steering(mid, apex, span, links)
    gap = np.diff(np.r_[apex, length+apex[0]])
    turn = np.pi*(gap+np.roll(gap, 1))/length + lean-np.roll(lean, 1)
    limit = np.minimum(width/RADIUS, np.pi)
    if limit.sum() < 2*np.pi:
        return None
    turn = np.clip(turn, -limit, limit)
    # Correct only the three closure residuals. The derivative of the final
    # position wrt a turn includes every following chord and part of this arc.
    # Cap nonlinear iterations on infeasible plans before relaxing the turns.
    for _ in range(24):
        heading = (np.r_[0., np.cumsum(turn)][after]
                   - turn[prev]*outgoing + turn[following]*incoming)
        chord = np.exp(1j*heading)*step
        end = chord.sum()
        error = np.array([2*np.pi-turn.sum(), -end.real/length, -end.imag/length])
        if max(abs(error)) < 1e-11:
            return np.r_[0j, np.cumsum(chord)]

        def derivative(component):
            full = np.bincount(after, component, minlength=len(apex)+1)[1:]
            left = np.bincount(prev, component*outgoing, minlength=len(apex))
            right = np.bincount(following, component*incoming, minlength=len(apex))
            return (np.cumsum(full[::-1])[::-1]-left+right)/length

        jac = np.array([np.ones(len(turn)), derivative(-chord.imag), derivative(chord.real)])
        free = np.ones(len(turn), bool)
        while free.any():
            delta = np.linalg.lstsq(jac[:, free], error, rcond=None)[0]
            locked = (abs(turn[free]) >= limit[free]) & (turn[free]*delta > 0)
            if not locked.any():
                turn[free] += delta
                turn = np.clip(turn, -limit, limit)
                break
            free[np.flatnonzero(free)[locked]] = False
        if not free.any():
            break
    return None


def _clear(path, lanes=3):
    """Room between non-neighbouring arms including the widest shoulders and pits. Pure."""
    # Check every fifth 2 m chord. Ten metres cover the two half sample gaps,
    # 32 m on the pit side and 24 m on the opposing field fit three lanes
    # plus a mixed fourth. Each extra lane adds half its width on both arms.
    clearance = 66 + max(0, lanes-3)*songcourse.CIRCUIT_LANE
    cells = {}
    samples = path[:-1:5]
    for i, p in enumerate(samples):
        x, z = int(np.floor(p.real/clearance)), int(np.floor(p.imag/clearance))
        for a in range(x-1, x+2):
            for b in range(z-1, z+2):
                for j in cells.get((a, b), ()):
                    # Within a half turn at minimum radius the local radius
                    # bound already keeps both offset curves in order.
                    if min(i-j, len(samples)-i+j) > 11 and abs(p-samples[j]) < clearance:
                        return False
        cells.setdefault((x, z), []).append(i)
    return True


def _outline(distance, rise, plan, song, lanes):
    """Preserve each chord's 3D length and close the lap at the song accents. Pure."""
    length = distance[-1]
    step = np.sqrt(np.diff(distance)**2-rise**2)
    for apex, lean, span in (plan, _corrections(*plan, length)):
        if len(apex) < 3:
            continue
        room = _room(apex, length)
        links = _phrasing(song, apex, length)
        # First use the musical spans. Only broaden arcs or ease steering
        # when closure, minimum radius or clearance would otherwise fail.
        # Stretch a bar into the adjoining musical interval. The geometric
        # mean leaves a straight on sustained notes and joins close accents.
        sweep = np.minimum(room, np.sqrt(room*span[:, None]/2))
        for space, joined in ((sweep, links), (room, links), (room, None)):
            for gain in (1., .75, .5, .25, 0.):
                path = _close(distance, step, apex, gain*lean, space, joined)
                if path is not None and _clear(path, lanes):
                    return path, rise
    # A clip too short for separate accents still needs a level grid and
    # two complete turnarounds. Opposite arcs close even at minimum length.
    apex = length*np.array([.25, .75])
    # Pair each climb with the opposite descent. Equal projected chords
    # cancel in plan while the energy contrast still gives the clip height.
    first, second = np.split(rise, 2)
    mid = (distance[:-1]+distance[1:])/2
    fade = np.clip((np.minimum(mid, length-mid)-PIT)/RADIUS, 0., 1.)
    paired = (first-second)/2*np.minimum(*np.split(fade, 2))
    rise = np.r_[paired, -paired]
    step = np.sqrt(np.diff(distance)**2-rise**2)
    return _close(distance, step, apex, np.zeros(2), np.full((2, 2), length/4-PIT)), rise


def _rise(song, d):
    """Vertical displacement per chord from the local energy surplus. Pure."""
    if not np.ptp(song.energy):
        return np.zeros(len(d)-1)
    at = (d[:-1]+d[1:])/2
    level = np.interp(at, song.station*d[-1]/song.metres(song.duration), np.r_[song.energy, song.energy[-1]])
    reach = min(d[-1]/4, song.metres(song.bar))
    level = songcourse.smooth(at, level, reach)
    fade = np.clip((np.minimum(at, d[-1]-at)-PIT)/reach, 0., 1.)
    # Subtract the weighted mean to rejoin the grid level. Cap sustained
    # grades at 5.5% so the rising outside edge still has room for banking.
    grade = fade*(level-np.average(level, weights=fade*np.diff(d)))
    return grade*(.055/max(abs(grade).max(), np.ptp(song.energy)/2, .055))*np.diff(d)


def frames(analysis, length_percent=100, lanes=3, *, curviness=100):
    """A periodic banked racing deck from the song's beats, notes and energy. Pure."""
    song = songcourse.Pace(analysis)
    # Scale the playable lap, including the pit minimum for short clips.
    # Fit the accents at that length so the spacing of the deck rows stays fixed.
    length = max(MIN_LAP, song.metres(song.duration))*(length_percent/100)
    # Equal half laps for the shortest clips. Use exact 2 m chords next to
    # the line so the first 2 m chevron falls on the first deck interval.
    d = np.linspace(0., length, 2*int(np.ceil(length/4))+1)
    half = len(d)//2
    d[1], d[half-1] = 2., length/2-2.
    d[half:] = d[:half+1]+length/2
    apex, lean, span = _plan(analysis, song, length, songcourse.steering_detail(curviness))
    # Solve in positive winding. The first distinct accent chooses the sense
    # of the lap. With no contour keep the left-hand return
    # and the garage apron on the outside of the loop.
    direction = np.sign(lean[lean != 0][0]) if lean.any() else -1.
    path, rise = _outline(d, _rise(song, d), (apex, direction*lean, span), song, lanes)
    path[-1] = 0.
    height = np.r_[0., np.cumsum(rise)]
    grade = rise/abs(np.diff(path))
    yaw = np.unwrap(np.angle(np.diff(path)))
    heading = direction*(yaw+np.r_[yaw[-1]-2*np.pi, yaw[:-1]])/2
    curvature = direction*np.diff(np.r_[yaw[-1]-2*np.pi, yaw])/np.diff(d)
    # Six degrees raises the seven-lane outer edge by less than two metres.
    # Smooth a full reversal over the time needed to
    # steer, so the outside lane does not acquire a sharp vertical crease.
    roll = -np.deg2rad(6)*np.tanh(curvature*RADIUS*2)
    roll = songcourse.smooth(d[:-1], roll, RADIUS)
    roll *= np.clip((np.minimum(d[:-1], length-d[:-1])-PIT)/RADIUS, 0., 1.)
    axes = songcourse.banked_axes(heading, (grade+np.roll(grade, 1))/2, roll, lanes*songcourse.CIRCUIT_LANE/2)
    rows = np.column_stack((d, direction*path.imag, height, -path.real, np.vstack((axes, axes[0]))))
    rows[-1, 1:] = rows[0, 1:]
    return rows
