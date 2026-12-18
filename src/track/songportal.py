"""Numbered Space tunnel displays for the overhead bezels in portal.glb."""
import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app import paths
from track import obj_to_kn5


def _symbol(draw, x, y, leaving):
    """Draw the split arch and two pairs of inward or outward chevrons at pixel origin x, y."""
    for sign, colour in ((-1, (255, 54, 194)), (1, (41, 224, 255))):
        a = x+106
        angle = 180 if sign < 0 else 270
        draw.arc((a-36, y+20, a+36, y+92), angle, angle+90, colour, 10)
        draw.line((a+sign*31, y+56, a+sign*31, y+89), colour, 10)
        direction = sign if leaving else -sign
        for j in (0, 1):
            tip = x+288+sign*(243+j*20)+direction*8
            draw.line([(tip-direction*16, y+32), (tip, y+56), (tip-direction*16, y+80)], colour, 8)


def _crystal(draw, x, y, leaving):
    """Draw the faceted ice marker and two inward or outward chevrons at x, y."""
    for side in (-1, 1):
        for j in range(2):
            tip = x+288+side*(237+j*26)
            tail = tip+side*(-21 if leaving else 21)
            draw.line([(tail, y+18), (tip, y+56), (tail, y+94)], (88, 247, 253), 10)
    for i in range(6):
        a = i*np.pi/3
        def point(r, t=0.):
            return x+107+r*np.cos(a+t), y+56+r*np.sin(a+t)
        draw.polygon([point(6), point(29, -.25), point(47), point(29, .25)], (172, 241, 255))
        draw.line([point(12), point(40)], (27, 147, 212), 3)


def _magma(draw, x, y, leaving):
    """Draw a glowing lava drop in a basalt arch and two pairs of ember chevrons at x, y."""
    a = x+106
    draw.arc((a-40, y+16, a+40, y+96), 180, 360, (255, 120, 30), 10)
    draw.line((a-35, y+56, a-35, y+92), (255, 120, 30), 10)
    draw.line((a+35, y+56, a+35, y+92), (255, 120, 30), 10)
    draw.polygon([(a, y+34), (a+15, y+66), (a, y+82), (a-15, y+66)], (255, 196, 70))
    draw.ellipse((a-15, y+56, a+15, y+84), (255, 196, 70))
    for side in (-1, 1):
        for j, colour in ((0, (255, 86, 18)), (1, (255, 150, 40))):
            tip = x+288+side*(237+j*26)
            tail = tip+side*(-21 if leaving else 21)
            draw.line([(tail, y+20), (tip, y+56), (tail, y+92)], colour, 10)


def _atlas(portals, origin, *, ice=False, lava=False):
    """PNG and UVs for the entry and departure of each span in portals, numbered from origin. Pure."""
    # One row per tunnel, with a second bank of columns on long courses to stay below 16k pixels.
    rows = min(len(portals), 128)
    image = Image.new("RGB", (1152*((len(portals)+rows-1)//rows), 112*rows), (22, 8, 5) if lava else (8, 12, 24))
    draw = ImageDraw.Draw(image)
    font = str(Path(paths.FONTS, "LiberationSans-Bold.ttf"))
    number, long_number, length, unit = (ImageFont.truetype(font, size) for size in (103, 87, 81, 52))
    accent, white = ((255, 128, 36), (255, 228, 196)) if lava else ((41, 224, 255), (214, 240, 255))
    uv = []
    # The approach has room for one tunnel before timing starts. Give it 00.
    first = 0 if portals[0][0] < origin else 1
    for i, (start, end) in enumerate(portals):
        y = i%rows*112
        for side in (0, 1):
            x = (2*(i//rows)+side)*576
            (_crystal if ice else _magma if lava else _symbol)(draw, x, y, side)
            draw.text((x+226, y+52), f"{i+first:02}", white, font=number if i+first < 100 else long_number, anchor="mm")
            draw.line((x+317, y+23, x+317, y+89), (150, 64, 30) if lava else (96, 123, 162), 3)
            draw.text((x+461, y+53), str(round(end-start)), accent, font=length, anchor="rm")
            draw.text((x+465, y+62), "m", accent, font=unit, anchor="lm")
            uv.extend(((x+2, y+110), (x+574, y+110), (x+574, y+2), (x+2, y+2)))
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue(), np.array(uv)/image.size


def signs(deck, portals, origin, material, *, ice=False, lava=False):
    """Fit the screens for portals to the banked deck using the supplied origin and material index. Pure."""
    texture, uv = _atlas(portals, origin, ice=ice, lava=lava)
    # Face of the sign is 1.236 m ahead of the rib. Keep the display clear of the graphite backing.
    mid, right, up = deck.frame(np.ravel(portals)-1.25)
    return texture, screens(mid, right, up, uv, material)


def screens(mid, right, up, uv, material):
    """Fit the display quads into the portal bezels at the supplied road frames. Pure."""
    x = np.array([-2.88, 2.88, 2.88, -2.88])
    y = np.array([6.07, 6.07, 7.19, 7.19])
    points = mid[:, None] + x[:, None]*right[:, None] + y[:, None]*up[:, None]
    faces = np.array([[0, 1, 2], [0, 2, 3]]) + np.arange(len(mid))[:, None, None]*4
    nodes = obj_to_kn5.mesh_nodes("nocol_music_portal_sign", material, True, points.reshape(-1, 3),
                                  uv*[1, -1], faces.reshape(-1, 3))
    return nodes

def panels(portals, origin, *, ice=False):
    """Yield the numbered entry and exit screens as separate PNGs for reused live portals. Pure."""
    atlas, uv = _atlas(portals, origin, ice=ice)
    image = Image.open(io.BytesIO(atlas))
    for coords in uv.reshape(-1, 4, 2):
        x, y = np.rint(coords.min(axis=0)*image.size).astype(int)-2
        panel = image.crop((x, y, x+576, y+112))
        stream = io.BytesIO()
        panel.save(stream, "PNG")
        yield stream.getvalue()
