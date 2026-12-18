"""Common distance-based lap measurements for reference lines and song Circuit candidates."""
import numpy as np


def _limit(v2, step, acceleration):
    """Propagate a constant longitudinal limit round a closed speed envelope. Pure."""
    # v² at j cannot exceed v² at i plus 2a times the distance travelled.
    # A second lap brings the restriction across start/finish.
    gain = 2*acceleration*step*np.arange(2*len(v2))
    return (np.minimum.accumulate(np.tile(v2, 2)-gain)+gain)[len(v2):]


def braking(speed):
    """Peak and following minimum indices with at least 60 km/h swing each way. Pure."""
    # Hysteresis counts a multi-apex approach once. A 60 km/h recovery takes
    # over three seconds at the model's acceleration, so a brief lift cannot split it.
    start = int(np.argmax(speed))
    high = low = start
    slowing = False
    pairs = []
    for i in range(start, start+len(speed)+1):
        i %= len(speed)
        if slowing:
            if speed[i] < speed[low]:
                low = i
            if speed[i]-speed[low] >= 60:
                pairs.append((high, low))
                slowing, high = False, i
        else:
            if speed[i] >= speed[high]:
                high = i
            if speed[high]-speed[i] >= 60:
                slowing, low = True, i
    return pairs


def _runs(mask):
    """Starts and lengths of true runs on a ring. Pure."""
    starts = np.flatnonzero(mask & ~np.roll(mask, 1))
    if not len(starts):
        return np.array([0]), np.array([int(mask.sum())])
    ends = np.flatnonzero(~mask & np.roll(mask, 1))
    return starts, (np.roll(ends, -int(ends[0] < starts[0]))-starts) % len(mask)


def _corners(k, step):
    """Apex radii, integrated angles, intervals and linked direction changes. Pure."""
    # Above 500 m radius even the 260 km/h reference car can stay flat.
    # Ignore steering corrections smaller than ten degrees on the recorded line.
    bends = []
    for sign in (-1, 1):
        for i, count in zip(*_runs(sign*k > 1/500)):
            section = k[np.arange(i, i+count) % len(k)]
            angle = np.degrees(section.sum()*step)
            if abs(angle) >= 10:
                index = np.argmax(abs(section))
                bends.append(((i+index) % len(k), 1/abs(section[index]), angle))
    if not bends:
        return [], [], [], 0
    apex, radii, turns = np.array(sorted(bends)).T
    gaps = np.diff(np.r_[apex, apex[0]+len(k)])*step
    # Up to about five seconds at 145 km/h between opposite apexes.
    links = (gaps < 200) & (turns*np.roll(turns, -1) < 0)
    return radii.tolist(), turns.tolist(), gaps.tolist(), int(links.sum())


def profile(points, normals=None):
    """Closed XYZ racing line in metres, optional surface normals, and model speeds in km/h. Pure."""
    p = np.vstack((points, points[0])).astype(float)
    station = np.r_[0., np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    length = station[-1]
    # Two-metre stations match the deck. A 20 m chord on each side averages
    # tyre-scale noise without spanning an entire typical hairpin.
    n = max(40, round(length/2))
    step = length/n
    grid = np.arange(n)*step
    x, y, z = [np.interp(grid, station, axis) for axis in p.T]
    path = x + 1j*z
    reach = min(n//4, round(20/step))
    ahead = np.roll(path, -reach)-path
    behind = path-np.roll(path, reach)
    k = np.angle(ahead*behind.conj())/(reach*step)
    # A single comparison car for all laps. No aero, banking or gradient
    # advantage. 12 m/s² lateral, 10 braking and 5 accelerating, capped at 260.
    v2 = np.minimum(12/np.maximum(abs(k), 1e-8), (260/3.6)**2)
    v2 = _limit(_limit(v2[::-1], step, 10)[::-1], step, 5)
    speed = np.sqrt(v2)*3.6
    pairs = braking(speed)
    drops = [float(speed[i]-speed[j]) for i, j in pairs]
    # A large stop from high speed is an opportunity, not proof of two viable lines.
    passing = sum(int(speed[i] >= 200 and speed[j] < 120) for i, j in pairs)
    radii, turns, gaps, changes = _corners(k, step)
    straights = _runs(abs(k) < 1/500)[1]*step
    grade = (np.roll(y, -reach)-np.roll(y, reach))/(2*reach*step)
    metrics = dict(km=length/1000, turn_deg_km=np.degrees(abs(k).sum())*step*1000/length,
                   climb_m=np.ptp(y), grade_pct=max(abs(grade))*100,
                   min_kmh=speed.min(), median_kmh=np.median(speed), max_kmh=speed.max(),
                   slow_pct=100*np.mean(speed < 120), fast_pct=100*np.mean(speed > 200),
                   brakes=len(pairs), brakes_km=len(pairs)*1000/length, passing=passing, changes=changes,
                   longest_straight_m=straights.max(), longest_fast_m=_runs(speed > 200)[1].max()*step,
                   radius_m=radii, angle_deg=turns, interval_m=gaps, straight_m=straights[straights >= 50].tolist(),
                   drop_kmh=drops, braking_m=[float((j-i)%n*step) for i, j in pairs],
                   recovery_m=[float((pairs[(a+1)%len(pairs)][0]-j)%n*step) for a, (_, j) in enumerate(pairs)])
    # Song timing gates divide the lap into thirds. The same distances on
    # references allow comparison independent of their actual sector gates.
    metrics["thirds"] = [
        dict(turn_deg=float(np.degrees(abs(k[idx]).sum()*step)),
             mean_kmh=float(1/np.mean(1/speed[idx])),
             slow_pct=float(100*np.mean(speed[idx] < 120)),
             fast_pct=float(100*np.mean(speed[idx] > 200)))
        for idx in np.array_split(np.arange(n), 3)]
    if normals is not None:
        nx, ny, nz = [np.interp(grid, station, axis) for axis in np.vstack((normals, normals[0])).T]
        right = (ahead+behind)*1j/np.maximum(abs(ahead+behind), 1e-8)
        roll = np.arctan2(nx*right.real+nz*right.imag, ny)
        metrics["bank_deg_p95"] = float(np.percentile(abs(np.degrees(roll)), 95))
    return metrics
