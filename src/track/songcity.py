"""Place repeatable neon street fronts outside the song track's force field."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random
import shutil

import numpy as np

from app.paths import ROOT


class Footprints:
    """Horizontal road and building footprints indexed by the city block they intersect."""

    def __init__(self):
        self.cells = defaultdict(list)
        self.polygons = []

    @staticmethod
    def _cells(poly):
        """Grid keys covering the bounding box of an XZ polygon. Pure."""
        # About two shopfronts per bucket keeps the road checks local on long songs.
        lo, hi = np.floor(np.array([poly.min(axis=0), poly.max(axis=0)])/32.).astype(int)
        return ((x, z) for x in range(lo[0], hi[0]+1) for z in range(lo[1], hi[1]+1))

    def add(self, poly):
        """Index one convex four-corner XZ footprint."""
        for cell in self._cells(poly):
            self.cells[cell].append(len(self.polygons))
        self.polygons.append(poly)

    def overlaps(self, poly):
        """Check candidate neighbours on the separating axes of both footprints. Pure."""
        ids = {i for cell in self._cells(poly) for i in self.cells.get(cell, ())}
        if not ids:
            return False
        nearby = np.array([self.polygons[i] for i in ids])
        edges = np.roll(nearby, -1, axis=1)-nearby
        own = np.roll(poly, -1, axis=0)-poly
        dirs = np.concatenate((edges, np.broadcast_to(own, edges.shape)), axis=1)
        axes = dirs[:, :, ::-1]*[-1., 1.]
        a = np.einsum("nki,ji->nkj", axes, poly)
        b = np.einsum("nki,nji->nkj", axes, nearby)
        separate = (a.max(axis=2) < b.min(axis=2)) | (b.max(axis=2) < a.min(axis=2))
        return bool(np.any(~separate.any(axis=1)))


def _at(distance, points, station):
    """Interpolate one sampled wall position at a distance along its length. Pure."""
    return np.array([np.interp(station, distance, axis) for axis in points.T])


def _front(wall, distance, start, end, outward_hint, model, setback=.35):
    """Fit a vertical storefront to the sloping wall chord and keep its curb outside. Pure."""
    a, b = (_at(distance, wall, t) for t in (start, end))
    delta = b-a
    chord = np.linalg.norm(delta)
    horizontal = np.hypot(delta[0], delta[2])
    if horizontal < .9*model["width"]:
        # On a folded inside edge the frontage projects past the curve at both ends.
        return None
    forward = delta/chord
    outward = np.array([-delta[2], 0., delta[0]]) / horizontal
    if outward @ outward_hint < 0:
        outward, forward = -outward, -forward
    lo, hi = np.searchsorted(distance, (start, end))
    rim = wall[lo:hi]
    # The long rigid front clears the furthest protruding part of the curved collision wall.
    inset = setback + np.max((rim-a) @ outward, initial=0.)
    pos = (a+b)*.5 + inset*outward
    side = forward*model["width"]*.5
    rear = outward*model["depth"]
    footprint = np.array([pos-side, pos+side, pos+side+rear, pos-side+rear])[:, [0, 2]]
    return dict(pos=pos.round(4).tolist(), forward=forward.round(6).tolist(),
                outward=outward.round(6).tolist(), variant=model["name"]), footprint


def frontages(left, right, pit, variants, seed, *, choose=None, clear=None, setback=.35, space=None, sites=None):
    """Place seeded modules, optionally keeping footprints and the two rows of occupied deck intervals."""
    if space is None:
        space = Footprints()
    for a, b, c, d in zip(left[:-1], right[:-1], right[1:], left[1:]):
        space.add(np.array((a, b, c, d))[:, [0, 2]])
    rng = random.Random(seed)
    blocks = []
    for side, (wall, other) in enumerate(((left, right), (right, left))):
        distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(wall, axis=0), axis=1))]
        start = .5
        previous = None
        while start < distance[-1]:
            model = choose(rng, np.interp(start, distance, pit.deck.distance), previous) if choose else rng.choice(variants)
            end = start+model["width"]
            if end > distance[-1]:
                break
            mid = (start+end)*.5
            station = np.interp(mid, distance, pit.deck.distance)
            # Keep the entire front and a sightline of one frontage clear at the pit mouths.
            half_span = .5*np.diff(np.interp([start, end], distance, pit.deck.distance))[0]
            open_street = (clear(station, half_span) if clear else
                           wall is left or abs(pit.offset(station)) > pit.access_end+half_span+model["width"])
            if open_street:
                hint = _at(distance, wall, mid)-_at(distance, other, mid)
                placement = _front(wall, distance, start, end, hint, model, setback)
                if placement:
                    block, footprint = placement
                    if not space.overlaps(footprint):
                        space.add(footprint)
                        blocks.append(block)
                        if sites is not None:
                            sites[side].append((station-half_span, station+half_span))
                        previous = model
                    elif choose:
                        # Inside a bend the back corners converge. Try the next metre of curb
                        # before abandoning a whole shop bay to the gap.
                        start += 1.
                        continue
            # A narrow service joint separates neighbouring curb modules.
            start = end+rng.uniform(.25, .75)
    return blocks


def music_curves(analysis):
    """Beat timestamps and normalized energy envelope in seconds of soundtrack playback. Pure."""
    duration, dt = float(analysis["duration"]), float(analysis["window_dt"])
    energy = np.clip(np.asarray(analysis["energy"], dtype=float), 0., 1.)
    beats = sorted(float(t) for t in analysis.get("beat_times", ()) if 0 <= t < duration)
    bpm, phase = float(analysis.get("bpm") or 0.), 0.
    if not beats and bpm > 0:
        # Imported recordings have energy windows. Align the pulse to their onsets.
        period = 60./bpm
        rises = np.maximum(0., np.diff(energy, prepend=energy[0]))
        strength = rises.sum()
        wave = np.sum(rises*np.exp(2j*np.pi*np.arange(len(energy))*dt/period))
        if strength > .001 and abs(wave) > .12*strength:
            phase = float(np.angle(wave) % (2*np.pi))*period/(2*np.pi)
        else:
            bpm = 0.
    return dict(duration=duration, window_dt=dt, energy=energy.round(4).tolist(), beats=beats, bpm=bpm, phase=phase)


def write(extension, left, right, pit, analysis, title):
    """Package one shared city library, the seeded placements and the selected recording's timing."""
    assets = Path(ROOT, "assets/music/neoncity")
    variants = json.loads((assets/"layout.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256(title.encode())
    digest.update(np.asarray(pit.deck.centre, dtype="<f4").tobytes())
    blocks = frontages(left, right, pit, variants, int.from_bytes(digest.digest()[:8], "little"))
    layout = dict(blocks=blocks, music=music_curves(analysis))
    (extension/"map2lap_neoncity.json").write_text(json.dumps(layout, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    for name in ("map2lap_neoncity.kn5", "map2lap_neoncity_mask.png"):
        shutil.copyfile(assets/name, extension/name)
    shutil.copyfile(Path(__file__).with_name("map2lap_neoncity.hlsl"), extension/"map2lap_neoncity.hlsl")
