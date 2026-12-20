"""Centre caps on the rotating wheel axis, using the same artwork and seat in preview and AC."""
import base64
from io import BytesIO
import json
from pathlib import Path
import re

import numpy as np
from PIL import Image, ImageOps

from app import garagecoats, garagedecals, garagepaint, garagerims, garagesidewall
from track import kn5


def _png(image):
    """Small raster for the showroom. Pure."""
    stream = BytesIO()
    image.save(stream, "PNG")
    return garagedecals.PNG + base64.b64encode(stream.getvalue()).decode("ascii")


def brands(ac):
    """One badge per brand from the local car cards. Never fetch artwork from the network."""
    found = {}
    for root in sorted(Path(ac, "content/cars").iterdir()):
        ui = root / "ui"
        badge, card = ui / "badge.png", ui / "ui_car.json"
        if (not badge.is_file() or (root / "map2lap_garage.json").exists()
                or any(p.is_symlink() or p.is_junction() for p in (root, ui, badge, card))):
            continue
        try:
            name = json.loads(card.read_text(encoding="utf-8-sig"), strict=False).get("brand")
            if not isinstance(name, str) or not name.strip() or name.strip().casefold() in found:
                continue
            with Image.open(badge, formats=["PNG"]) as source:
                source.thumbnail((256, 256))
                image = source.convert("RGBA")
                if image.getbbox():
                    found[name.strip().casefold()] = dict(name=name.strip(), image=_png(image))
        except (OSError, ValueError, AttributeError, Image.DecompressionBombError):
            continue
    return dict(items=[found[k] for k in sorted(found)])


def validate(caps):
    """Validate keyed cap colours, automatic or manual diameters in mm and local motifs."""
    if not isinstance(caps, dict) or not caps:
        raise ValueError("Invalid centre caps")
    result = {}
    for corner, item in caps.items():
        if corner not in garagesidewall.CORNERS or not isinstance(item, dict):
            raise ValueError("Invalid wheel")
        diameter, symbol = item.get("diameter"), item.get("symbol")
        if (type(diameter) is not int or not (diameter == 0 or 20 <= diameter <= 120)
                or not all(isinstance(item.get(k), str) and re.fullmatch("#[0-9a-fA-F]{6}", item[k])
                           for k in ("color", "symbolInk") if k == "color" or k in item)
                or not (symbol in ("none", "upload") or garagedecals.contains(symbol))):
            raise ValueError("Invalid centre cap")
        result[corner] = {k: item[k] for k in ("color", "symbol", "diameter", "symbolInk") if k in item}
        if "matchRim" in item:
            if not isinstance(item["matchRim"], bool):
                raise ValueError("Invalid centre cap colour mode")
            result[corner]["matchRim"] = item["matchRim"]
        if "coat" in item:
            coat = garagepaint.validate_coat(item["coat"])
            result[corner]["coat"] = coat | {"color": item["color"].upper()}
        if symbol == "upload":
            garagedecals.image(symbol, item.get("image"))
            result[corner]["image"] = item["image"]
    return result


def artwork(design):
    """Centre a badge on an opaque cap so it also covers a factory print."""
    image = Image.new("RGBA", (256, 256), design["color"])
    if design["symbol"] == "none":
        return image
    logo = garagedecals.image(design["symbol"], design.get("image"))
    logo = logo.crop(logo.getbbox())
    if ink := design.get("symbolInk"):
        alpha = logo.getchannel("A")
        logo = Image.new("RGBA", logo.size, ink)
        logo.putalpha(alpha)
    # Fit the furthest visible pixel, including on rectangular badges with
    # transparent corners. Reserve a thin border for the physical bevel.
    y, x = np.nonzero(np.asarray(logo.getchannel("A")) >= 8)
    extent = np.hypot(abs(x+.5-logo.width/2)+.5, abs(y+.5-logo.height/2)+.5).max()
    size = min(246, int(123*max(logo.size)/extent))
    logo = ImageOps.contain(logo, (size, size), Image.Resampling.LANCZOS)
    image.alpha_composite(logo, ((256-logo.width)//2, (256-logo.height)//2))
    return image


def _ring(v, faces, lip):
    """Find the smallest circular seam around the axle. Pure."""
    yz = v[:, 1:]
    r = np.linalg.norm(yz, axis=1)
    # A cap normally sits inside the bolt circle. Include smaller centre locks,
    # but exclude the tiny inner bore and the paths around the spokes.
    near = (r > .08*lip) & (r < .19*lip)
    a, b = faces.ravel(), np.roll(faces, -1, axis=1).ravel()
    # Allow sub-mm deviations from the axle and single precision model offsets.
    tol = .004*lip
    keep = near[a] & near[b] & (abs(r[a]-r[b]) < tol) & (abs(v[a, 0]-v[b, 0]) < tol)
    if not keep.any():
        return None
    a, b = a[keep], b[keep]
    angles = np.arctan2(yz[:, 0], yz[:, 1])
    start = angles[a]
    arc = (angles[b]-start+np.pi) % (2*np.pi)-np.pi
    # Test the actual edge arcs at 15-degree intervals. A cluster of separate
    # nuts has gaps even if its bounding box is centred perfectly on the axle.
    rays = np.arange(24)*(2*np.pi/24)
    distance = (rays[None, :]-(start+arc/2)[:, None]+np.pi) % (2*np.pi)-np.pi
    hits = abs(distance) <= abs(arc[:, None])/2+1e-6
    radii = (r[a]+r[b])/2
    for radius in np.unique(np.round(radii/tol))*tol:
        band = abs(radii-radius) < tol
        if hits[band].any(axis=0).all():
            return np.median(radii[band])
    return None


def _seat(target, donor, sign, diameter):
    """Measure the foremost centre surface and infer a cap radius, even with no badge. Pure."""
    mapping = garagerims._mapping(donor, target) if donor is not target else np.eye(4)
    hub = garagerims._hub_fit(donor, target, mapping)
    lip = target.seat()[0]
    points, badges, rings = [], [], []
    for mesh, frame in donor.meshes:
        frame = frame @ mapping
        mesh = garagerims._seated(mesh, frame, hub)
        v = mesh.vertices["pos"] @ frame[:3, :3] + frame[3, :3] - target.pivot
        points.append(v)
        yz = v[:, 1:]
        width = np.ptp(yz, axis=0)
        # A separate, flat badge quad covers the axle even though all four
        # vertices are outside the printed circle. Rotating it preserves its side.
        if (len(v) == 4 and np.ptp(v[:, 0]) < .001 and
                np.linalg.norm(yz.min(0)+yz.max(0)) < .1*width.min()):
            side = np.linalg.norm(yz[1:]-yz[0], axis=1)
            if .09*lip < side.min() and side.max() < .55*lip:
                badges.append((side.min()/2, np.max(sign*v[:, 0])))
        if not diameter and (ring := _ring(v, mesh.indices.reshape(-1, 3), lip)) is not None:
            rings.append(ring)
    # A badge takes precedence over a smaller bore. A seamless face gets
    # a conventional 30 mm cap radius. Leave a narrow overlap over factory ink.
    if diameter:
        radius = diameter/2000
    elif badges:
        radius = max(badges)[0]+.001
    elif rings:
        radius = min(rings)+.0004
    else:
        radius = min(.15*lip, .03)
    v = np.vstack(points)
    r = np.linalg.norm(v[:, 1:], axis=1)
    near = r <= max(radius+.0005, r.min()+.0005)
    x = sign*v[near, 0]
    distance = np.minimum(r[near]/radius, 1)
    # Estimate the original curvature between the crown and outer seat. Flat
    # discs retain a small rolled edge. Limit the rise to a deep centre lock.
    edge = x[distance >= .9].max(initial=-np.inf)
    rise = np.clip((x.max()-edge)/radius, .06, .75) if np.isfinite(edge) else .06
    profile = _profile(rise)
    radii, heights, _ = np.asarray(profile).T
    # Fit the underside against every ring. Using the tip as the base would
    # leave the edge floating above a rounded hub. Flat decals span the face.
    base = np.max(x-radius*np.interp(distance, radii, heights))
    centre = target.pivot.copy()
    # Sub-millimetre separation prevents depth fighting on flat faces.
    centre[0] += sign*(max([base]+[x for _, x in badges])+.0006)
    return centre, radius, profile


def seats(model, donors, designs, main=True):
    """Cap centres in the installed model's frame. Lower LODs can omit wheels entirely."""
    try:
        mounts = garagerims._mounts(model)
    except ValueError:
        if main:
            raise
        return {}
    result = {}
    for corner, design in designs.items():
        target = mounts.get((corner, False))
        source = donors[corner][0].get((corner, False)) if corner in donors else target
        if not target or not source:
            if main:
                raise ValueError("No rotating hub for this cap")
            continue
        try:
            result[corner] = _seat(target, source, 1 if corner[0] == "L" else -1, design["diameter"])
        except ValueError:
            if main:
                raise
    return result


def preview(path, paths, designs):
    """Project cap seats into the showroom axes and include their matching PNGs."""
    positions = seats(kn5.read(path, bind_pose=True), garagerims.sources(paths), designs)
    return {corner: dict(centre=(centre*[-1, 1, -1]).tolist(), radius=radius,
                         profile=profile, segments=_SEGMENTS, image=_png(artwork(designs[corner])))
            for corner, (centre, radius, profile) in positions.items()}


def _profile(rise):
    """Normalised radius, height and outward slope of the cap in the showroom and AC. Pure."""
    # The last 4% rounds off the edge outside the printed area.
    crown = [(r, .012+rise*(1-r*r), 2*rise*r) for r in np.linspace(0, .96, 9)]
    return crown + [(.985, .009+.03*rise, .3+2*rise), (1., 0., 1.1+2*rise)]


_SEGMENTS = 64  # Subpixel chord error in a wheel close-up.


def _disc(corner, centre, radius, profile, frame, material):
    """Crowned face with upright, outward-facing artwork on either side of the car. Pure."""
    sign = 1 if corner[0] == "L" else -1
    angles = np.arange(_SEGMENTS) * (2*np.pi/_SEGMENTS)
    u, v = np.cos(angles), np.sin(angles)
    vertices = np.zeros(1+_SEGMENTS*(len(profile)-1), kn5.VERTEX)
    vertices["pos"][0] = centre + [sign*radius*profile[0][1], 0, 0]
    vertices["normal"][0, 0] = sign
    vertices["tangent"][0, 2] = -sign
    vertices["uv"][0] = .5
    edge = np.arange(1, _SEGMENTS+1)
    faces = [np.column_stack((edge*0, edge, np.roll(edge, -1)))]
    for i, (r, height, slope) in enumerate(profile[1:]):
        a = edge+i*_SEGMENTS
        vertices["pos"][a] = centre + radius*np.column_stack((np.full_like(u, sign*height), r*v, -sign*r*u))
        vertices["normal"][a] = np.column_stack((np.full_like(u, sign), slope*v, -sign*slope*u))
        vertices["tangent"][a] = np.column_stack((-sign*slope*u, u*0, np.full_like(u, -sign)))
        vertices["uv"][a] = np.column_stack((.5+.5*r*u, .5-.5*r*v))
        if i:
            b = np.roll(a, -1)
            faces.extend([np.column_stack((a-_SEGMENTS, a, b)), np.column_stack((a-_SEGMENTS, b, b-_SEGMENTS))])
    name = "M2L_Cap_"+corner
    node = kn5.Node(2, name, 1, visible=1, vertices=vertices, indices=np.vstack(faces).ravel())
    return garagerims._mesh(node, np.linalg.inv(frame), material, name)


def append(model, positions, designs, images):
    """Mount the cap under the rotating wheel so both sharp and blurred rims share it."""
    cache = {}
    def visit(node, parent):
        if node.cls != 1:
            return
        frame = np.asarray(node.matrix).reshape(4, 4) @ parent
        corner = node.name.upper()[-2:]
        if node.name.upper() == "WHEEL_"+corner and corner in positions:
            design = designs[corner]
            key = json.dumps(design, sort_keys=True)
            if key not in cache:
                name = "M2L_Cap_"+corner
                cache[key] = len(model["materials"])
                values = dict(ksAmbient=.5, ksDiffuse=.5, ksSpecular=.35, ksSpecularEXP=80)
                material = name
                if coat := design.get("coat"):
                    values.update(garagecoats._values(coat))
                    material = garagecoats.coat_name(cache[key], coat)
                props = [(k, v, (0, 0), (0, 0, 0), (0, 0, 0, 0)) for k, v in values.items()]
                model["materials"].append(kn5.Material(material, "ksPerPixel", 0, 0, 0, props, [("txDiffuse", 0, name+".dds")]))
                images.append((name+".dds", garagecoats._dds(artwork(design))))
            node.children.append(_disc(corner, *positions[corner], frame, cache[key]))
            return
        for child in node.children:
            visit(child, frame)
    visit(model["root"], np.eye(4))
