"""AC's terrain spacing, shared by collision ground, water and draped markings.

The optional BNE_AC_GRID_M=1 mode samples the graded surface every metre: it can retain a narrow crest
between the legacy 2 m samples. It does not change heightmap's BeamNG block dimensions or the source elevation.
The ordinary build stays at 2 m. Other spacings need their own seam, portal and export checks before use.
"""
import os

import numpy as np


def spacing(value):
    """The supported AC terrain spacing in metres from a switch's text. Pure."""
    try:
        cell = float(value)
    except (ValueError, TypeError):
        cell = 0.0
    if cell not in (1.0, 2.0):
        raise ValueError("BNE_AC_GRID_M must be 1 or 2 metres")
    return cell


CELL = spacing(os.environ.get("BNE_AC_GRID_M", "2"))


def road_lattice(frame, elev, grader, x, y, cell=CELL):
    """Sample the AC lattice with a shared halo for bounded pavement smoothing."""
    reach = int(round(4.0 / cell)) if grader is not None else 0
    gx, gy = np.meshgrid(x[0] - reach*cell + np.arange(len(x) + 2*reach)*cell,
                         y[0] - reach*cell + np.arange(len(y) + 2*reach)*cell)
    xy = np.ascontiguousarray(np.column_stack((gx.ravel(), gy.ravel())))
    la, lo, _ = frame.enu_to_geodetic(*xy.T, 0.)
    z = np.asarray(frame.geodetic_to_enu(la, lo, elev(la, lo))[2]).reshape(gx.shape)
    if not reach:
        return z
    import fast
    from roads.walks import _blocker_segments

    corners = [0, gx.shape[1]-1, -gx.shape[1], -1]
    plans = grader.plans(np.asarray(la)[corners], np.asarray(lo)[corners])
    roads = [(p.xy, p.road_half) for p in plans if not p.tunnel and p.road_half > 0.]
    segs, starts, widths = _blocker_segments(roads)
    paved = np.asarray(fast._ef.inside_blockers(xy, segs, starts, widths)).reshape(z.shape)
    protected = np.zeros(len(xy), bool)
    for p in plans:
        for side, at in enumerate((0, -1)):
            if p.abut[side] or p.portals[side] is not None:
                delta = xy-p.xy[at]
                protected |= (delta*delta).sum(1) <= (p.road_half+4.)**2
    return smooth_pavement(z, paved & ~protected.reshape(z.shape), cell)


def smooth_pavement(z, paved, cell):
    """Reduce short pavement ripples while preserving linear grades, kerbs and sharp banks."""
    halo = int(round(4.0 / cell))
    inner = (slice(halo, -halo),)*2
    centre, on = z[inner], paved[inner]
    correction = np.zeros_like(centre)
    weights = np.zeros_like(centre)
    height, width = centre.shape
    for distance in (2., 4.):
        step = int(round(distance / cell))
        for dx, dy in ((step, 0), (0, step), (step, step), (step, -step)):
            a = (slice(halo-dy, halo-dy+height), slice(halo-dx, halo-dx+width))
            b = (slice(halo+dy, halo+dy+height), slice(halo+dx, halo+dx+width))
            # Opposite pavement samples must have a plausible grade all the way across.
            span = np.hypot(dx, dy)*cell
            valid = on & paved[a] & paved[b] & (abs(z[a]-centre) < .20*span) & (abs(z[b]-centre) < .20*span)
            weight = valid * (2. / span)
            correction += np.where(valid, (z[a]+z[b])/2-centre, 0.) * weight
            weights += weight
    return centre + np.clip(correction / np.maximum(weights, 1.), -.15, .15)
