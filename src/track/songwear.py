"""Wear and road lettering on the Space deck, placed by the road's bends and the song's quiet parts.

map2lap_roadwear.lua draws the deck once more and scales each finished pixel, so AC's lighting, shadows and the road's
glow stay. It finds lane and metre in the deck's own UV: u across the lane atlas (songtrack._road_material), v the
distance / 16, stored negated in the kn5. map2lap_roadwear.png holds one column per atlas lane and one row per row
metres of that distance (row_length): R worn enamel, G swapped cassettes, B the lane lettering (where its word
begins, see _mask), A 255 minus stardust. The extra column holds the paint tile in G.
Everything is rare on purpose: the road should look lived in, not damaged.
"""
from dataclasses import dataclass
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app import paths, songnotes
from track import songcourse, songroute

# A bend tighter than this gets SLOW before it: the radius songroute already treats as a tight bend.
TIGHT = 45.
# The inner lane of a bend tighter than this is worn: below it cars hold the inside line through the bend.
WORN = 120.
# The word is painted SLOW_BEFORE metres before the bend begins, SLOW_LENGTH long, at most once every SLOW_GAP.
SLOW_BEFORE, SLOW_LENGTH, SLOW_GAP = 50., 6., 300.
# Wear patches keep GAP metres between them and together cover at most SHARE of the lanes' length.
GAP, SHARE = 150., .06
# Mean metres between chances of a few swapped cassettes; a cassette of the road texture is CASSETTE metres long.
SWAP_EVERY, CASSETTE = 400., 8.
# SLOW's start is stored in steps of SLOW_STEP metres (see slow_code).
SLOW_STEP = .05


@dataclass(frozen=True)
class Patch:
    kind: str           # "worn", "swapped", "dust" or "slow"
    lane: int           # atlas lane, 0 on the left
    start: float        # metres of the deck's distance
    end: float
    width: int = 1      # contiguous lanes, starting at lane


@dataclass(frozen=True)
class Kilometre:
    km: int
    centre: float       # metres along the deck


def kilometres(bounds, patches):
    """Distance paint from start gate to finish, leaving SLOW and the gate aprons clear. Pure."""
    start, finish = bounds
    warnings = {p.start for p in patches if p.kind == "slow"}
    marks = []
    for km in range(2, int((finish - start)/1000) + 1, 2):
        centre = start + km*1000
        # Keep the same 30 m clear at the gates as for SLOW. Move a conflicting label by five
        # cassettes so the driver can read the two separately, preferably before the warning.
        if centre + SLOW_LENGTH/2 > finish - 30.:
            break
        for at in (centre, centre - 5*CASSETTE, centre + 5*CASSETTE):
            if at + SLOW_LENGTH/2 <= finish - 30. and all(
                    abs(at - (w + SLOW_LENGTH/2)) >= 3*CASSETTE for w in warnings):
                marks.append(Kilometre(km, at))
                break
    return marks


def dust_lanes(ways, draw):
    """Contiguous lanes from one edge of ways, using one uniform draw in [0, 1). Pure."""
    # Keep the original coin toss for the wind direction. Within each half, most drifts
    # hug the edge (60%), some reach the next lane (30%), a few cross the road (10%).
    fraction = (draw*2) % 1
    width = 1 if fraction < .6 else 2 if fraction < .9 else len(ways)
    return ways[:width] if draw < .5 else ways[-width:]


def curvature(distance, centre, right):
    """Signed curvature of the deck's middle per row, positive to the right, smoothed over about 10 m. Pure.

    distance: metres per row; centre: (n, 3) middle of each row; right: (n, 3) unit vectors to the right."""
    tangent = np.gradient(centre, distance, axis=0)
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1), 1e-9)[:, None]
    bend = (np.gradient(tangent, distance, axis=0)*right).sum(axis=1)
    step = max(float(np.median(np.diff(distance))), 1e-3)
    reach = max(1, int(round(5./step)))
    kernel = np.ones(2*reach + 1)/(2*reach + 1)
    return np.convolve(np.pad(bend, reach, mode="edge"), kernel, mode="valid")


def bends(distance, signed, radius, shortest):
    """(start, end, sign) of each stretch tighter than radius and at least shortest metres long. Pure."""
    tight = abs(signed) > 1/radius
    edges = np.flatnonzero(np.diff(np.r_[0, tight.astype(int), 0]))
    result = []
    for a, b in zip(edges[::2], edges[1::2]):
        if distance[b - 1] - distance[a] >= shortest:
            result.append((float(distance[a]), float(distance[b - 1]), int(np.sign(signed[a:b].sum()))))
    return result


def visible_lanes(uv, panels):
    """(first, last) atlas lane fully on the road per deck row, from the u of its left and right edge. Pure."""
    rows = np.asarray(uv).reshape(-1, 3, 2)
    first = np.ceil(rows[:, 0, 0]*panels - 1e-3).astype(int)
    last = np.floor(rows[:, 2, 0]*panels + 1e-3).astype(int) - 1
    return first, last


def quiet_parts(analysis):
    """(start, end) seconds of the song's quietest third of parts, ranked like songroute's lane changes. Pure."""
    a = songroute.measured(analysis)
    parts = a.get("sections") or songnotes.sections(np.clip(np.asarray(a["energy"], float), 0, 1), float(a["window_dt"]))
    if not parts or "mean_energy" not in parts[0]:
        return []
    duration = float(a["duration"])
    starts = [float(p["start_t"]) for p in parts]
    ends = [float(p.get("end_t", e)) for p, e in zip(parts, [*starts[1:], duration])]
    energy = np.array([p["mean_energy"] for p in parts])
    levels = np.unique(energy)
    if len(levels) < 2:
        return []
    low = np.quantile(levels, 1/3)
    return [(s, e) for s, e, m in zip(starts, ends, energy) if m < low]


def song_seconds(analysis, kind, setting, distance, ride):
    """The song's second at each distance: the Route's own pace, a loop's share of its lap. Pure."""
    if kind == "route":
        return songcourse.Pace(songroute.measured(analysis), int(setting)).seconds(distance)
    start, end = ride
    return np.clip((distance - start)/max(end - start, 1e-6), 0, 1)*float(analysis["duration"])


def _lanes_over(distance, lanes, start, end):
    """The atlas lanes on the road along all of [start, end]. Pure."""
    first, last = lanes
    inside = (distance >= start) & (distance <= end)
    if not inside.any():
        inside = np.abs(distance - (start + end)/2) == np.abs(distance - (start + end)/2).min()
    return range(int(first[inside].max()), int(last[inside].min()) + 1)


def slow_words(distance, signed, lanes, ride):
    """SLOW in every lane before each tight bend, at most one every SLOW_GAP metres. Pure."""
    words, last = [], -np.inf
    for start, _, _ in bends(distance, signed, TIGHT, 8.):
        # On the coarsest grid of slow_code, so the shader finds the start exactly on any road.
        end = round((start - SLOW_BEFORE)/(2*SLOW_STEP))*2*SLOW_STEP
        begin = end - SLOW_LENGTH
        if begin < ride[0] or end > ride[1] or begin - last < SLOW_GAP:
            continue
        words += [Patch("slow", lane, begin, end) for lane in _lanes_over(distance, lanes, begin, end)]
        last = begin
    return words


def _candidates(distance, signed, lanes, quiet, ride, rng):
    """Wear patches the song and road would allow, before gaps and share are applied. Pure but for rng."""
    at = lambda metres: bool(quiet[np.abs(distance - metres).argmin()])
    found = []
    for start, end, sign in bends(distance, signed, WORN, 20.):
        start, end = max(start, ride[0]), min(end, start + 120., ride[1])
        ways = _lanes_over(distance, lanes, start, end)
        if end - start >= 20. and ways and rng.random() < (.5 if at((start + end)/2) else .25):
            found.append(Patch("worn", ways[-1] if sign > 0 else ways[0], start, end))
    metres = ride[0] + rng.exponential(SWAP_EVERY)
    while metres < ride[1] - 3*CASSETTE:
        start = float(np.ceil(metres/CASSETTE)*CASSETTE)
        end = start + CASSETTE*int(rng.integers(1, 4))
        ways = _lanes_over(distance, lanes, start, end)
        if ways and rng.random() < (.9 if at(metres) else .5):
            found.append(Patch("swapped", int(rng.choice(list(ways))), start, end))
        metres += rng.exponential(SWAP_EVERY)
    inside = np.flatnonzero(np.diff(np.r_[0, quiet.astype(int), 0]))
    for a, b in zip(inside[::2], inside[1::2]):
        lo, hi = max(distance[a], ride[0]), min(distance[b - 1], ride[1])
        length = float(rng.uniform(40., 120.))
        if hi - lo >= length and rng.random() < .7:
            start = float(rng.uniform(lo, hi - length))
            ways = _lanes_over(distance, lanes, start, start + length)
            if ways:
                span = dust_lanes(ways, rng.random())
                found.append(Patch("dust", span[0], start, start + length, len(span)))
    return found


def plan(distance, signed, lanes, quiet, ride, rng):
    """SLOW words and wear patches for one deck. Pure but for rng.

    distance: metres per deck row; signed: see curvature; lanes: see visible_lanes; quiet: bool per row, in a
    quiet part of the song; ride: (start, end) metres the patches may use, the grid and runout left out."""
    lanes_mean = float(np.mean(lanes[1] - lanes[0] + 1))
    budget = SHARE*(ride[1] - ride[0])*lanes_mean
    found = _candidates(distance, signed, lanes, quiet, ride, rng)
    kept = []
    for i in rng.permutation(len(found)):
        p = found[i]
        cost = (p.end - p.start)*p.width
        if cost <= budget and all(p.start - q.end >= GAP or q.start - p.end >= GAP for q in kept):
            kept.append(p)
            budget -= cost
    return slow_words(distance, signed, lanes, ride) + sorted(kept, key=lambda p: p.start)


def _ramp(d, start, end, fade):
    """0..1 over [start, end] with fade metres of soft ends. Pure."""
    return np.clip(np.minimum(d - start, end - d)/fade + .5, 0, 1)


def row_length(length):
    """Metres per row: 2, or 4 or 8 on very long roads, so rows fit a texture and stay on the cassette grid. Pure."""
    return next((row for row in (2., 4.) if length/row < 16000), 8.)


def slow_code(row):
    """(step, margin) of SLOW's start in channel B: (1 + (row middle - start + margin)/step)/255 stays below 1. Pure."""
    return (SLOW_STEP if row <= 4 else 2*SLOW_STEP), row/2


def _paint_rows(d, row, start):
    """Overlapping rows and the word start relative to each row centre, in byte steps. Pure."""
    step, margin = slow_code(row)
    near = (d + row/2 > start) & (d - row/2 < start + SLOW_LENGTH)
    return near, (1 + np.round((d[near] - start + margin)/step))/255


def _mask(origin, length, panels, patches, row, marks=(), spans=()):
    """RGBA wear and lettering per lane. spans lists the continuous lanes for each mark. Pure."""
    count = int(np.ceil(length/row)) + 2
    d = origin + (np.arange(count) + .5)*row
    data = np.zeros((count, panels + 1, 4), np.float32)
    data[..., 3] = 1.
    for p in patches:
        column = data[:, p.lane]
        if p.kind == "worn":
            column[:, 0] = np.maximum(column[:, 0], _ramp(d, p.start, p.end, 12.))
        elif p.kind == "swapped":
            column[:, 1] = np.maximum(column[:, 1], (d >= p.start) & (d < p.end))
        elif p.kind == "dust":
            dust = data[:, p.lane:p.lane+p.width, 3]
            dust[:] = np.minimum(dust, 1 - _ramp(d, p.start, p.end, 15.)[:, None])
        else:
            near, column_code = _paint_rows(d, row, p.start)
            column[near, 2] = column_code
    for tile, (mark, span) in enumerate(zip(marks, spans, strict=True), 1):
        near, code = _paint_rows(d, row, mark.centre - SLOW_LENGTH/2)
        # Each lane uses the same lettering coordinates as SLOW. Only the tile is shared.
        data[near, span.start:span.stop, 2] = code[:, None]
        data[near, -1, 1] = tile/255
    return np.uint8(np.round(np.clip(data, 0, 1)*255))


def lettering(marks):
    """Padded square grid of paint tiles, SLOW followed by the kilometre marks in road order."""
    font = ImageFont.truetype(os.path.join(paths.FONTS, "LiberationSans-Bold.ttf"), 300)
    columns = int(np.ceil(np.sqrt(len(marks) + 1)))
    image = Image.new("L", (1024*columns, 320*columns), 0)
    draw = ImageDraw.Draw(image)
    for tile, label in enumerate(["SLOW"] + [f"{m.km} KM" for m in marks]):
        x, y = tile % columns * 1024, tile // columns * 320
        box = draw.textbbox((0, 0), label, font=font)
        word = Image.new("L", (box[2] - box[0], box[3] - box[1]), 0)
        ImageDraw.Draw(word).text((-box[0], -box[1]), label, fill=255, font=font)
        if tile:
            # Fine rules frame the smaller distance text, clear of the mip padding.
            for line in (36, 284):
                draw.line((x+80, y+line, x+944, y+line), fill=220, width=8)
            image.paste(word.resize((816, 176), Image.LANCZOS), (x+104, y+72))
        else:
            image.paste(word.resize((960, 256), Image.LANCZOS), (32, 32))
    return image, columns


def write(extension, deck, uv, panels, pitch, ride_distance, analysis, kind, setting, *, wet=False, enamel=True):
    """Write map2lap_roadwear.png, its lettering and .json for the Space deck into extension; return the patches.

    deck: (rows, 3, 3) left, middle and right of each deck row; uv: the deck's UV before the kn5 negates v;
    enamel: False on a road of plain asphalt, which keeps the lettering only: no scratches, cassettes or stardust.
    pitch: metres per lane; ride_distance: the song frames' distance, without grid approach and runout."""
    rows = np.asarray(uv).reshape(-1, 3, 2)
    distance = rows[:, 0, 1]*16
    right = deck[:, 2] - deck[:, 0]
    right /= np.maximum(np.linalg.norm(right, axis=1), 1e-9)[:, None]
    signed = curvature(distance, deck[:, 1], right)
    ride = (float(ride_distance[0]) + 30., float(ride_distance[-1]) - 30.)
    seconds = song_seconds(analysis, kind, setting, distance, ride)
    quiet = np.zeros(len(distance), bool)
    for start, end in quiet_parts(analysis):
        quiet |= (seconds >= start) & (seconds < end)
    rng = songcourse.Pace(songroute.measured(analysis)).rng()
    lanes = visible_lanes(uv, panels)
    patches = [p for p in plan(distance, signed, lanes, quiet, ride, rng) if enamel or p.kind == "slow"]
    origin = float(np.floor(distance.min()/CASSETTE)*CASSETTE)
    length = float(distance.max() - origin)
    row = row_length(length)
    marks = kilometres((ride_distance[0], ride_distance[-1]), patches)
    paint, columns = lettering(marks)
    paint.save(extension/"map2lap_roadwear_paint.png")
    spans = [_lanes_over(distance, lanes, m.centre - SLOW_LENGTH/2, m.centre + SLOW_LENGTH/2) for m in marks]
    mask = _mask(origin, length, panels, patches, row, marks, spans)
    Image.fromarray(mask).save(extension/"map2lap_roadwear.png")
    (extension/"map2lap_roadwear.json").write_text(json.dumps({
        "panels": panels, "row": row, "origin": origin, "lane": pitch, "columns": columns, "wet": wet,
        "slow": dict(zip(("length", "step", "margin"), (SLOW_LENGTH, *slow_code(row))))}), encoding="utf-8")
    return patches
