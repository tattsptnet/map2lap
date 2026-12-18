"""Measure the live PCM and publish open Route sections from the latest musical phrase."""
import io
from pathlib import Path
import socket

import numpy as np
import soundfile as sf

from app import songnotes
from track import songcourse, songrace, songroute, songtrack

# The music worker sends signed 16-bit mono at the CSP output rate.
RATE = 48000
BATCH = 10*RATE*2
HISTORY = 18*BATCH
# Eight 96 m sections cover ten seconds at 276 km/h. Lua takes the newest
# completed phrase when the next section group enters the visible window.
D = np.arange(385)*2.


def analyse(pcm):
    """Single's note, beat and band measurements on a mono PCM window. Pure."""
    stream = io.BytesIO()
    sf.write(stream, np.frombuffer(pcm, dtype="<i2"), RATE, format="WAV")
    stream.seek(0)
    return songnotes.measure(stream)


class History:
    """Up to three minutes of the broadcast, never written to disk."""
    def __init__(self):
        self.pcm = bytearray()
        self.remaining = BATCH

    def feed(self, data):
        """Yield one measurement per ten seconds, even across partial TCP reads."""
        while data:
            take = min(self.remaining, len(data))
            self.remaining -= take
            self.pcm.extend(data[:take])
            data = data[take:]
            if len(self.pcm) > HISTORY:
                del self.pcm[:-HISTORY]
            if not self.remaining:
                self.remaining = BATCH
                yield analyse(self.pcm)


def _phrase(notes):
    """Turn targets and grades of the last ten seconds relative to the preceding music. Pure."""
    song = songcourse.Pace(notes)
    at = np.arange(0., song.duration+songroute.STEP_S, songroute.STEP_S)
    begin = max(0., song.duration-10)
    loud = np.interp(at, song.time[:-1], song.energy)
    bar = songroute.BAR_S*125/230
    curve = songroute._melody(notes, at, bar)
    if curve is None:
        curve = songroute._blurred(loud, bar)
    contrast = curve-songroute._blurred(curve, 10*bar)
    # Steer at melody peaks. In sustained passages use the strongest
    # beat in each bar and leave more time to turn at slower tempos.
    peaks = songroute._turning_points(curve)[1:-1]
    beats = np.asarray(notes.get("beat_times", []))[::4]
    if not len(beats):
        beats = np.arange(begin+song.bar/2, song.duration, song.bar)
    times = list(at[peaks][at[peaks]>begin])
    candidates = [t for t in beats if t>begin]
    if len(times)<3:
        times.extend(candidates)
    # Keep one broad steering input per 96 m at most. Reserve straight
    # tangents at each end for banking, the pit strip and the next group.
    metres = D[-1]/(song.duration-begin)
    keep = []
    for t in times:
        p = (t-begin)*metres
        if 62 < p < D[-1]-62 and all(abs(p-other)>=96 for other in keep):
            keep.append(p)
    if len(keep)<3:
        keep = list(np.linspace(96, D[-1]-96, max(3,round(10/song.bar))))
    apex = np.sort(keep)
    idx = np.rint((begin+apex/metres)/songroute.STEP_S).astype(int)
    height = contrast[idx]
    scale = max(.025, np.percentile(abs(contrast), 85))
    # Limit the heading to the forward half-plane so independently
    # generated sections cannot fold back across their predecessors.
    limit = np.deg2rad(66)
    target = limit*np.tanh(height/scale)
    if np.ptp(target[:-1]) < .6:
        # Even a sustained pitch has accents. Alternate their exits, with
        # strength relative to the whole window, not a random corner list.
        target = (.35+.65*loud[idx])*np.where(np.arange(len(idx))%2, -1., 1.)
        if np.mean(height)<0:
            target *= -1
    target[-1] = 0.
    notes = dict(notes, band_energy=notes.get("band_energy") or [song.energy]*3)
    bounds = np.r_[round(begin/songroute.STEP_S), idx, len(at)-1]
    grade = np.asarray(songroute._grades(notes, at, bounds))
    return apex, target, grade, song


def _yaw(apex, target, grid):
    """Apply the shared eased steering ramps, retaining space for four lanes and runoff. Pure."""
    gap = np.diff(apex)/2
    span = np.column_stack((np.r_[apex[0]-(120 if grid else 24), gap], np.r_[gap, D[-1]-24-apex[-1]]))
    width, after, prev, following, outgoing, incoming = songrace._steering(D[:-1]+1, apex, span, None)
    # 34 m leaves room beyond the outer shoulder and the audio offsets.
    # Limit both ends so the exit can always reach the next level tangent.
    limit = width/34
    reach = np.cumsum(limit[::-1])[::-1]
    angles = np.r_[0., target]
    angles[:-1] = np.clip(angles[:-1], -reach, reach)
    for i, delta in enumerate(limit):
        angles[i+1] = np.clip(angles[i+1], angles[i]-delta, angles[i]+delta)
    turn = np.diff(angles)
    return angles[after]-turn[prev]*outgoing+turn[following]*incoming


def frames(notes, *, grid=False):
    """Four interchangeable banked profiles of the new open section. Pure."""
    apex, target, grades, song = _phrase(notes)
    if grid:
        # Only the very first 96 m are the permanent KN5 launch strip.
        apex = 96+apex*(D[-1]-96)/D[-1]
    yaw = _yaw(apex, target, grid)
    heading = (np.r_[0., yaw]+np.r_[yaw, 0.])/2
    x = np.r_[0., np.cumsum(2*np.sin(yaw))]
    z = np.r_[0., np.cumsum(-2*np.cos(yaw))]
    k = np.gradient(heading, D)
    bank = songcourse.smooth(D, np.clip(-12*k, -.105, .105), 35)
    bank *= np.clip(np.minimum(D-(96 if grid else 0), D[-1]-D)/35, 0., 1.)
    # Compare each phrase to the station history. Taper added or removed
    # lanes to the three-lane join, keeping tight inside lanes unobstructed.
    recent = song.energy[-round(10/song.dt):].mean()
    low, high = np.quantile(song.energy, [.33,.67])
    change = 1 if recent>high else -1 if recent<low else 0
    wide = np.where((D>=(190 if grid else 96)) & (D<=D[-1]-96), change*2., 0.)
    if change>0 and abs(k).max()>1/45:
        wide[:] = 0
    half = 6+songcourse.smooth(D, wide, songcourse.LANE_TAPER/2)
    result = {}
    raw = grades[np.searchsorted(apex, D)]
    for profile in songroute.PROFILES:
        # Extend the level gates virtually, so the same Route grade filter
        # can blend a short phrase without consuming its whole approach.
        pad = 500
        distance = np.arange(0., D[-1]+2*pad+1, 2.)
        profile_grade = songroute._profile(distance, np.pad(raw, pad//2), song, profile)[pad//2:-pad//2]
        t = np.clip(np.minimum(D-(96 if grid else 0), D[-1]-D)/140, 0., 1.)
        grade = profile_grade*t*t*(3-2*t)
        rise = np.r_[0., np.cumsum(grade[1:]+grade[:-1])]
        axes = songcourse.banked_axes(heading, grade, bank, half)
        result[profile] = np.column_stack((D, x, rise, z, axes))
    return result


def publish(ext, notes, revision):
    """Atomically publish four profile frames and their shared lane and clearance data."""
    from track import songliveworld
    profiles = frames(notes)
    base = profiles["mountain"]
    side = base[:,4:7]
    width = np.linalg.norm(side, axis=1)
    field = songroute.fields(base[:,1:4], side)
    free = np.maximum(0., songliveworld._room(base, width)-songroute.SHOULDER_WIDTH-field)
    u = songtrack.panel_u(width/2, 3, 5)
    # Match the order of the four CSP height tables, starting with the
    # randomly selected opening profile.
    order = (ext/"live_order.txt").read_text().split()
    packet = np.column_stack((*(profiles[p] for p in order), u[:,0], u[:,2], free, field))
    temp = ext/"live_pending.csv"
    np.savetxt(temp, packet, delimiter=",", fmt="%.9g")
    temp.replace(ext/"live_turns.csv")
    (ext/"live_revision.txt").write_text(str(revision), encoding="ascii")


class Session:
    """Read the worker's local PCM feed in the independent AC session watcher."""
    def __init__(self, ext):
        self.ext = Path(ext)
        self.history = History()
        self.sock = None
        self.ready = False
        self.revision = int((self.ext/"live_revision.txt").read_text() or 0)

    def close(self):
        if self.sock:
            self.sock.close()
        self.sock = None
        self.ready = False

    def poll(self):
        """Consume available audio without delaying session cleanup on a stalled sender."""
        if self.sock is None:
            port = (self.ext/"live_audio.txt").read_text().strip()
            if not port:
                return
            token = (self.ext/"stream.txt").read_bytes().splitlines()[0]
            self.sock = socket.create_connection(("127.0.0.1",int(port)), timeout=1)
            self.sock.sendall(token)
            self.sock.setblocking(False)
            return
        try:
            if not self.ready:
                if self.sock.recv(1) != b"\x01":
                    self.close()
                    return
                self.ready = True
            while True:
                data = self.sock.recv(131072)
                if not data:
                    self.close()
                    return
                for notes in self.history.feed(data):
                    self.revision += 1
                    publish(self.ext, notes, self.revision)
        except BlockingIOError:
            return
