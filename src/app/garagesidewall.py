"""Outer tyre graphics in wheel coordinates, shared by the Garage preview and KN5 writer."""
from dataclasses import replace
from io import BytesIO
import math
from pathlib import Path
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app import garagecoats, garagedecals, garagepaint, paths
from track import kn5

CORNERS = ("LF", "RF", "LR", "RR")
STYLES = ("whitewall", "pinstripe", "twin", "redline", "goldline", "letters", "race")
SYMBOLS = ("none", "star", "bolt", "flag", "diamond", "heart")


def validate(design):
    """Check one wheel's artwork settings and the raster sent by the browser."""
    if not isinstance(design, dict):
        raise ValueError("Invalid tyre sidewall design")
    symbol = design.get("symbol")
    if not (design.get("style") in STYLES and (symbol in SYMBOLS or symbol == "upload" or garagedecals.contains(symbol))
            and type(design.get("repeat")) is int and 1 <= design["repeat"] <= 4
            and type(design.get("width")) is int and 1 <= design["width"] <= 80
            and isinstance(design.get("text"), str) and len(design["text"]) <= 32 and design["text"].isprintable()
            and all(isinstance(design.get(k), str) and re.fullmatch("#[0-9a-fA-F]{6}", design[k])
                    for k in ("ink", "stripe", "symbolInk") if k != "symbolInk" or k in design)
            and design.get("position", "between") in ("between", "before", "after")
            and type(design.get("rotation", 0)) is int and -180 <= design.get("rotation", 0) <= 180
            and type(design.get("letterHeight", 100)) is int and 50 <= design.get("letterHeight", 100) <= 150
            and type(design.get("letterSpacing", 0)) is int and -10 <= design.get("letterSpacing", 0) <= 50
            and type(design.get("symbolSize", 100)) is int and 50 <= design.get("symbolSize", 100) <= 150):
        raise ValueError("Invalid tyre sidewall design")
    result = {k: design[k] for k in ("style", "symbol", "repeat", "width", "text", "ink", "stripe")}
    for key in ("letterHeight", "letterSpacing"):
        if key in design:
            result[key] = design[key]
    if symbol != "none":
        for key in ("symbolInk", "rotation", "symbolSize", "position"):
            if key in design:
                result[key] = design[key]
    if symbol == "upload":
        garagedecals.image(symbol, design.get("image"))
        result["image"] = design["image"]
    return result


def selections(value):
    """Validate a map of wheel corners to independent markings."""
    if not isinstance(value, dict) or any(c not in CORNERS for c in value):
        raise ValueError("Invalid wheel")
    return {corner: validate(design) for corner, design in value.items()}


def profiles(groups, pivots, materials, rims=()):
    """Measure rubber from bead to shoulder across all tyre meshes of each rotating hub. Pure."""
    radii, widths = {}, {}
    for (corner, upright, index), group in groups.items():
        if corner not in pivots or upright or garagepaint.material_kind(materials[index]) != "tyres":
            continue
        for vertices, _, _ in group:
            if id(vertices) in rims:
                continue
            yz = vertices[:, 1:3] - pivots[corner][1:]
            radii.setdefault(corner, []).append(np.hypot(*yz.T))
            widths.setdefault(corner, []).append(vertices[:, 0])
    result = {}
    for corner, parts in radii.items():
        r = np.concatenate(parts)
        radius = float(r.max())
        if radius <= 0:
            continue
        # Ignore isolated centre vertices on closed low-detail discs. A sealed disc
        # has no measured bead, so confine the print to the outer third there.
        inner = round(float(np.quantile(r, .01)) * 100/radius)
        # A hub can be offset from the rubber midplane on a dished wheel.
        x = np.concatenate(widths[corner])
        centre = float((x.min()+x.max())/2) if np.ptp(x) else float(pivots[corner][0])
        result[corner] = dict(radius=radius, centre=centre, inner=inner if 35 <= inner <= 90 else 67)
    return result


def _symbol(name):
    """Draw a monochrome emblem without relying on glyph availability. Pure."""
    mask = Image.new("L", (128, 128))
    draw = ImageDraw.Draw(mask)
    if name == "star":
        draw.polygon([(64 + r*math.sin(i*math.pi/5), 66 - r*math.cos(i*math.pi/5))
                      for i in range(10) for r in [64 if i%2 == 0 else 28]], 255)
    elif name == "bolt":
        draw.polygon([(62, 0), (112, 0), (73, 48), (110, 48), (24, 127), (49, 73), (16, 73)], 255)
    elif name == "diamond":
        draw.polygon([(64, 0), (122, 64), (64, 127), (6, 64)], 255)
    elif name == "flag":
        draw.rectangle((4, 4, 13, 125), 255)
        for i in range(5):
            for j in range(4):
                if (i+j)%2 == 0:
                    draw.rectangle((14+22*i, 4+22*j, 35+22*i, 25+22*j), 255)
    elif name == "heart":
        draw.ellipse((1, 7, 68, 75), 255)
        draw.ellipse((60, 7, 127, 75), 255)
        draw.polygon([(8, 62), (64, 123), (120, 62), (64, 35)], 255)
    return mask


def _text(value, spacing):
    """Render the line with extra spacing in percent of its ink height. Return its original width for fitting."""
    font = ImageFont.truetype(str(Path(paths.FONTS, "ArchivoBlack-Regular.ttf")), 112)
    x, y, right, bottom = font.getbbox(value)
    width, height = right-x, bottom-y
    gap = height*spacing/100
    mask = Image.new("L", (max(1, width+round(gap*(len(value)-1))), max(1, height)))
    draw = ImageDraw.Draw(mask)
    if not spacing:
        draw.text((-x, -y), value, font=font, fill=255)
    else:
        for i, char in enumerate(value):
            # Include pair kerning in the advance before adding the requested gap.
            start = font.getlength(value[:i+1])-font.getlength(char)
            draw.text((round(start+i*gap)-x, -y), char, font=font, fill=255)
    return mask, max(1, width)


def _emblem(design):
    """Apply colour and clockwise rotation to a single decal before curving it around the tyre."""
    symbol = design["symbol"]
    if symbol in SYMBOLS:
        image = Image.new("RGBA", (128, 128), "white")
        image.putalpha(_symbol(symbol))
    else:
        image = garagedecals.image(symbol, design.get("image"))
    colour = design.get("symbolInk")
    if not colour and (symbol in SYMBOLS or symbol.startswith("game-")):
        colour = design["ink"]
    if colour:
        solid = Image.new("RGBA", image.size, colour)
        solid.putalpha(image.getchannel("A"))
        image = solid
    if design.get("rotation"):
        image = image.rotate(-design["rotation"], resample=Image.Resampling.BICUBIC, expand=True)
        image = image.crop(image.getbbox())
    return image


def _stamps(design, depth, length):
    """Fit one repeat within the usable sidewall and leave space between adjacent prints."""
    text = design["text"].strip()
    label, natural = _text(text, design.get("letterSpacing", 0)) if text else (None, 0)
    emblem = _emblem(design) if design["symbol"] != "none" else None
    pos = design.get("position", "between")
    adjacent = label and emblem and pos != "between"
    offset = 0
    if emblem:
        # Keep a lip on each edge. At most three quarters of the wall can carry the emblem.
        height = depth*.5*design.get("symbolSize", 100)/100
        scale = min(height/emblem.height, length*(.22 if label else .74)/emblem.width)
        width = scale*emblem.width
        if not label:
            yield emblem, 0, scale, scale
            return
        offset = length/2
    if label:
        room = .74*length
        if adjacent:
            space = min(.12*depth, .04*length)
            room = min(room, .92*length-width-space)
        # At 150% the ink still fits the printable 82% of the wall. Only squeeze
        # along the arc when extra spacing or size would run into the next repeat.
        height = min(depth*.53/label.height, room/natural)*design.get("letterHeight", 100)/100
        size = min(height, room/label.width)
        centre = 0
        if adjacent:
            sign = 1 if pos == "after" else -1
            centre = -sign*(width+space)/2
            offset = sign*(size*label.width+space)/2
        yield label, centre, size, height
    if emblem:
        yield emblem, offset, scale, scale


def artwork(design, inner):
    """Project a stripe, lettering and optional emblem onto a circular texture in side view."""
    # A 1024 px diameter gives even a low-profile sidewall about 80 pixels for lettering.
    half = 512
    axis = np.arange(-half, half, dtype=np.float32)+.5
    distance = np.hypot(axis[:, None], axis)
    bead = half*inner/100
    depth = half-bead
    # Stay off the tread and leave a lip along the rim, including on faceted distant tyres.
    centre = bead + .46*depth
    row, col = np.nonzero(np.abs(distance-centre) <= .41*depth)
    radial = distance[row, col] - centre
    angle = np.arctan2(axis[col], -axis[row])
    pitch = math.tau/design["repeat"]
    arc = ((angle + pitch/2) % pitch - pitch/2)*centre
    length = pitch*centre
    gap = np.zeros(len(row), bool)
    stamps = []
    for mask, offset, scale, vertical in _stamps(design, depth, length):
        x = (arc-offset+length/2) % length - length/2
        u = np.floor(mask.width/2+x/scale).astype(int)
        v = np.floor(mask.height/2-radial/vertical).astype(int)
        inside = np.flatnonzero((u >= 0) & (v >= 0) & (u < mask.width) & (v < mask.height))
        samples = np.asarray(mask)[v[inside], u[inside]]
        if mask.mode == "L":
            stamps.append((inside[samples >= 128], [*bytes.fromhex(design["ink"][1:]), 255]))
        else:
            visible = samples[:, 3] >= 128
            stamps.append((inside[visible], samples[visible]))
        gap[np.abs(x) < scale*mask.width/2 + depth*.18] = True
    width = depth*design["width"]/100
    style = design["style"]
    stripe = np.abs(radial) < width/2
    if style == "twin":
        stripe = np.abs(np.abs(radial) - .18*depth) < min(width/2, .14*depth)
    if style == "letters":
        stripe[:] = False
    elif style != "whitewall":
        stripe &= ~gap
    pixels = np.zeros((half*2, half*2, 4), dtype=np.uint8)
    pixels[row[stripe], col[stripe]] = [*bytes.fromhex(design["stripe"][1:]), 255]
    for indices, colour in stamps:
        pixels[row[indices], col[indices]] = colour
    return Image.fromarray(pixels)


def preview(request):
    """Render the same artwork as the KN5 material for the requested sidewall profile."""
    inner = request["inner"]
    if type(inner) is not int or not 35 <= inner <= 90:
        raise ValueError("Invalid tyre dimensions")
    stream = BytesIO()
    artwork(validate(request["design"]), inner).save(stream, "PNG", compress_level=1)
    return stream.getvalue()


def _material(name, design, inner):
    """Build a cutout print with its own colour map, leaving the rubber shader intact."""
    values = dict(ksAmbient=.45, ksDiffuse=.55, ksSpecular=.05, ksSpecularEXP=8, ksEmissive=0, ksAlphaRef=.5)
    props = [(k, v, (0, 0), (0, 0, 0), (0, 0, 0, 0)) for k, v in values.items()]
    image = name+".dds"
    return kn5.Material(name, "ksPerPixelAT", 0, 1, 0, props, [("txDiffuse", 0, image)]), (
        image, garagecoats._dds(artwork(design, inner)))


def _overlay(node, vertices, pivot, side, size, material):
    """Reuse the outward tyre faces under their animated parent, with planar UVs. Pure."""
    faces = node.indices.reshape(-1, 3)
    radius = size["radius"]
    outer = (vertices[faces, 0].mean(axis=1)-size["centre"])*side > 0
    if not outer.any():
        return None
    used, indices = np.unique(faces[outer].ravel(), return_inverse=True)
    v = node.vertices[used].copy()
    # A fraction of a millimetre separates the ink from the rubber in the depth buffer.
    v["pos"] += v["normal"]*.0006
    y, z = (vertices[used, 1:3]-pivot[1:]).T
    v["uv"] = np.column_stack((.5-side*z/(2*radius), .5-y/(2*radius)))
    return replace(node, name="M2L_Print_"+node.name, material=material, cast_shadows=0,
                   vertices=v, indices=indices, children=[], bs_radius=node.bs_radius+.0006)


def append(groups, nodes, pivots, materials, images, splits, designs, main, rims=()):
    """Append print siblings in a staged model. Simpler LODs can omit wheels entirely."""
    sizes = profiles(groups, pivots, materials, rims)
    cache, fitted = {}, set()
    for key, group in groups.items():
        corner, upright, index = key
        if corner not in designs or corner not in sizes or upright or garagepaint.material_kind(materials[index]) != "tyres":
            continue
        design, size = designs[corner], sizes[corner]
        stamp = (size["inner"], tuple(sorted(design.items())))
        for (vertices, _, _), node in zip(group, nodes[key], strict=True):
            if node.cls != 2 or id(vertices) in rims:
                continue
            overlay = _overlay(node, vertices, pivots[corner], -1 if corner[0] == "L" else 1,
                               size, cache.get(stamp, len(materials)))
            if overlay is None:
                continue
            if stamp not in cache:
                cache[stamp] = len(materials)
                material, image = _material(f"M2LP_Sidewall_{len(materials)}", design, size["inner"])
                materials.append(material)
                images.append(image)
            splits.setdefault(id(node), [node]).append(overlay)
            fitted.add(corner)
    if main and fitted != set(designs):
        raise ValueError("No matching tyre sidewall")
