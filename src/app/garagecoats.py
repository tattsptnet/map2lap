"""Paint finish shared by the showroom and the local AC material table."""
from dataclasses import replace
from io import BytesIO
import re
import struct

import numpy as np
from PIL import Image

from app import garagepaint


def base_colour(raw):
    """Representative sRGB colour of the underlying paint, ignoring the gloss in its alpha. Pure."""
    with Image.open(BytesIO(raw)) as image:
        colour = image.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
        return "#%02X%02X%02X" % colour


def solid_panels(material, textures, vertices, indices, zones):
    """Sample the embedded mask on each painted panel, independent of neighbouring panels. Pure."""
    slots = {k: fn.casefold() for k, _, fn in material.maps}
    raw = textures.get(slots.get("txDiffuse"))
    if not raw:
        return {}
    if zones[0][1] != "grille" and (
            garagepaint.material_kind(material) != "body" or carbon_skin(material)
            or "txDetail" not in slots or not any(k == "useDetail" and v for k, v, *_ in material.props)):
        return {}
    try:
        with Image.open(BytesIO(raw)) as image:
            mask = np.asarray(image.convert("RGBA"))
    except (OSError, ValueError, NotImplementedError):
        return {}
    colours = {}
    for i, (_, _, runs, *_) in enumerate(zones):
        faces = np.vstack([indices[b//3:(b+n)//3] for b,n in zip(runs[::2],runs[1::2])])
        uv = vertices[faces, 6:8]
        # Check centres and corners inset towards the centre to avoid the neighbouring
        # UV island at a seam. Any visible artwork or exposed paint keeps the mask.
        centre = uv.mean(axis=1, keepdims=True)
        probes = np.concatenate((centre, .75*uv + .25*centre), axis=1).reshape(-1,2)
        if not np.isfinite(probes).all():
            continue
        x,y = ((probes % 1) * mask.shape[1::-1]).astype(int).T
        pixels = mask[y,x]
        # Allow one RGB565 quantisation step of DDS noise in a solid opaque panel.
        if pixels[:,3].min() == 255 and np.ptp(pixels[:,:3], axis=0).max() <= 8:
            colours[i] = "#%02X%02X%02X" % tuple(np.median(pixels[:,:3], axis=0).astype(int))
    return colours


def carbon_skin(material):
    """Check for a painted shell with exposed carbon underneath its livery. Pure."""
    return (any(k == "txDetail" and "carbon" in fn.casefold() for k, _, fn in material.maps)
            and garagepaint.material_kind(material) == "body")


def skin_pigment(raw):
    """Find a dominant opaque colour in a carbon skin, ignoring shading and neutral print. Pure."""
    if not raw:
        return None
    with Image.open(BytesIO(raw)) as image:
        # Sample a small grid without averaging adjacent stickers into the paint.
        sample = np.asarray(image.resize((128, 128), Image.Resampling.NEAREST).convert("RGBA")).reshape(-1, 4)
    rgb = sample[:, :3].astype(np.float32)
    peak = rgb.max(axis=1)
    # Opaque, saturated paint only. Grey and very dark liveries are ambiguous.
    valid = (sample[:, 3] >= 192) & (peak >= 64) & (peak - rgb.min(axis=1) > .4 * peak)
    colours = rgb[valid]
    if not len(colours):
        return None
    # Group similar channel ratios across shadows and DDS compression. A logo
    # alone rarely spans a tenth of the atlas. Multicolour skins can fall back.
    ratios = colours / peak[valid, None]
    keys = np.rint(ratios * 6).astype(int) @ [49, 7, 1]
    matches = keys == np.bincount(keys).argmax()
    if matches.sum() < len(sample) / 10:
        return None
    return "#%02X%02X%02X" % tuple(np.median(colours[matches], axis=0).astype(int))


def _recolour(raw, pigment, colour):
    """Replace the main skin pigment at full resolution, retaining the original alpha. Pure."""
    key, target = (np.array(list(bytes.fromhex(c[1:])), dtype=np.float32) for c in (pigment, colour))
    with Image.open(BytesIO(raw)) as image:
        pixels = np.array(image.convert("RGBA"))
    # Limit float buffers on 4K atlases. Match the preview shader in garageSpray.ts.
    for start in range(0, len(pixels), 128):
        strip = pixels[start:start+128]
        rgb = strip[..., :3].astype(np.float32)
        peak = rgb.max(axis=2, keepdims=True)
        error = np.abs(rgb / np.maximum(peak, 1) - key / key.max()).max(axis=2, keepdims=True)
        # Feather colour edges across compression noise, leaving low-alpha carbon intact.
        weight = np.clip((.36 - error) / .18, 0, 1) * np.clip((strip[..., 3:4].astype(np.float32)/255 - .5)*4, 0, 1)
        strip[..., :3] = np.rint(rgb + weight * (np.minimum(255, target * (peak / key.max())) - rgb))
    return Image.fromarray(pixels)


def coat_name(index, coat):
    """Encode the controls so the copied model can reopen in the same studio lighting. Pure."""
    fields = [coat["color"][1:], coat["finish"], *(str(coat[k]) for k in garagepaint.CONTROLS)]
    return f"M2LP_{index}_" + "_".join(fields) + ("_cover" if coat.get("cover") else "")


def read_coat(name):
    """Read only our paint material names, never infer a coat from a kit's name. Pure."""
    match = re.fullmatch(r"M2LP_\d+_([A-F0-9]{6})_([a-z]+)_(\d{1,3})_(\d{1,3})_(\d{1,3})_(\d{1,3})", name.removesuffix("_cover"))
    if not match or match[2] not in garagepaint.FINISHES:
        return None
    values = dict(zip(garagepaint.CONTROLS, map(int, match.groups()[2:]), strict=True))
    if max(values.values()) <= 100:
        return dict(color="#"+match[1], finish=match[2], **values) | ({"cover": True} if name.endswith("_cover") else {})


def _values(coat):
    """Translate surface controls to AC's specular, sun, grazing reflection and flake repeat. Pure."""
    gloss, metal, flakes, clear = [coat[key]/100 for key in garagepaint.CONTROLS]
    # The gloss lobe narrows as the surface smooths. The upper range follows the
    # installed E30 car paint (exponents 50 and 1500). This is an appearance model.
    shine = gloss**2
    return dict(ksSpecular=.04 + shine*(.8 + .5*metal + .28*clear), ksSpecularEXP=3 + 105*shine,
                fresnelC=.008 + gloss*(.045 + .13*metal), fresnelEXP=3.5,
                fresnelMaxLevel=.025 + gloss*(.46 + .25*clear + .2*metal),
                sunSpecular=.25 + shine*(12 + 6*clear + 4*metal), sunSpecularEXP=12 + 2210*shine,
                detailUVMultiplier=80-68*flakes)


def _swatch(coat):
    """64 px repeating metal grain, also generated by garageSpray.ts for a live preview. Pure."""
    rgb = np.frombuffer(bytes.fromhex(coat["color"][1:]), dtype=np.uint8)
    y, x = np.indices((64, 64))
    seed = (x + 64*y + 1) * 16807 % 2147483647
    seed = seed * 16807 % 2147483647
    grain = ((seed % 255) - 127) * (coat["metal"] / 100) * .17
    pixels = np.empty((64, 64, 4), dtype=np.uint8)
    pixels[..., :3] = np.clip(np.floor(rgb + grain[..., None] + .5), 0, 255)
    pixels[..., 3] = np.clip(np.floor(6 + .68*coat["gloss"] + grain + .5), 0, 255)
    return Image.fromarray(pixels)


def _diffuse(coat, raw, *, tyre=False):
    """For single-map rims and solid panels keep the original shadow pattern and opacity. Pure."""
    if not raw:
        return _swatch(coat).convert("RGB").convert("RGBA")
    with Image.open(BytesIO(raw)) as image:
        # Keep full-resolution cutouts on coils. A reduced atlas suffices for rim shading.
        if not coat.get("cover"):
            image.thumbnail((1024, 1024))
        return tint(coat, image, tyre=tyre)


def tint(coat, image, *, tyre=False):
    """Apply a paint colour to a source image, retaining relief shading and alpha. Pure."""
    image = image.convert("RGBA")
    grey = np.asarray(image.convert("L"), dtype=np.float32)
    rgb = np.frombuffer(bytes.fromhex(coat["color"][1:]), dtype=np.uint8)
    # Dark rubber and spring cutouts can store the whole tread or winding
    # pattern in RGB. Keep half the paint in black grooves and reach full
    # colour at quarter grey. Match garageSpray.ts in the showroom.
    lift = tyre or coat.get("cover")
    shade = np.clip(.5 + 2*grey/255 if lift else .12 + 1.12*grey/255, 0, 1)
    pixels = np.array(image)
    pixels[..., :3] = np.rint(shade[..., None]*rgb).astype(np.uint8)
    return Image.fromarray(pixels)


def _weave(raw, colour):
    """Map the mean thread brightness to the requested sRGB colour, preserving alpha. Pure."""
    mean = np.array(list(bytes.fromhex(base_colour(raw)[1:])), dtype=np.float32)
    target = np.array(list(bytes.fromhex(colour[1:])), dtype=np.float32)
    weights = np.array([.299, .587, .114], dtype=np.float32)
    pivot = np.clip(mean @ weights, 1, 254)
    with Image.open(BytesIO(raw)) as image:
        pixels = np.array(image.convert("RGBA"))
    # Keep black gaps and bright fibres on either side of the tint. Match garageSpray.ts.
    for start in range(0,len(pixels),128):
        rgb = pixels[start:start+128, :, :3]
        grey = (rgb.astype(np.float32) @ weights)[..., None]
        shade = np.minimum(grey / pivot, 1)
        highlight = np.maximum(0, (grey - pivot) / (255 - pivot))
        rgb[:] = np.rint(target * shade + (255 - target) * highlight)
    return Image.fromarray(pixels)


def _dds(image):
    """BGRA8 with a full mip chain. The independent paint alpha must not premultiply the colour. Pure."""
    raw = BytesIO()
    image.save(raw, "DDS")
    header = bytearray(raw.getvalue()[:128])
    levels = []
    while True:
        levels.append(image.tobytes("raw", "BGRA"))
        if image.size == (1, 1):
            break
        size = max(1, image.width//2), max(1, image.height//2)
        image = Image.merge("RGBA", [band.resize(size, Image.Resampling.BOX) for band in image.split()])
    struct.pack_into("<I", header, 8, struct.unpack_from("<I", header, 8)[0] | 0x20000)
    struct.pack_into("<I", header, 28, len(levels))
    struct.pack_into("<I", header, 108, 0x401008)
    return bytes(header) + b"".join(levels)


def preview_detail(raw):
    """Supply missing DDS mip levels for the showroom's repeating detail maps. Pure."""
    if not raw.startswith(b"DDS ") or len(raw) < 128 or struct.unpack_from("<I", raw, 28)[0] > 1:
        return raw
    try:
        with Image.open(BytesIO(raw)) as image:
            return _dds(image.convert("RGBA"))
    except (OSError, ValueError, NotImplementedError):
        return raw  # Leave formats supported only by the browser to the DDS loader.


def grain_mid(colour):
    """Mean sRGB luminance of a repeating detail texture. Pure."""
    r,g,b = bytes.fromhex(colour[1:])
    return (.299*r + .587*g + .114*b)/255


def _grain(raw):
    """Neutral relief around the original grain's mean, preserving the specular mask. Pure."""
    mid = grain_mid(base_colour(raw))
    with Image.open(BytesIO(raw)) as image:
        pixels = np.array(image.convert("RGBA"))
    for start in range(0,len(pixels),128):
        rgb = pixels[start:start+128,:,:3]
        grey = rgb.astype(np.float32) @ np.array([.299,.587,.114],dtype=np.float32)/255
        # Leave headroom for light threads. Bound the gain near black so
        # compression noise on a flat plastic texture stays inconspicuous.
        relief = np.minimum(1, .94 + .4*(grey-mid)/max(mid,.1))
        rgb[:] = np.rint(255*relief[...,None])
    return Image.fromarray(pixels)


def detail_material(source, index, coat, read):
    """Tint trim and brake surfaces while retaining shading, grain, masks and shader properties."""
    name = f"M2LT_{index}_{coat['color'][1:]}"
    filename = name+".dds"
    slots = {k:fn for k,_,fn in source.maps}
    raw = read(slots["txDiffuse"]) if "txDiffuse" in slots else None
    if raw:
        with Image.open(BytesIO(raw)) as image:
            pixels = np.array(image.convert("RGBA"))
        target = np.frombuffer(bytes.fromhex(coat["color"][1:]), dtype=np.uint8)
        # Keep contrast on dark springs and grilles without losing the tint
        # on black trim. Work in strips to bound memory on large shared maps.
        for start in range(0,len(pixels),128):
            rgb = pixels[start:start+128,:,:3]
            grey = rgb.astype(np.float32) @ np.array([.299,.587,.114], dtype=np.float32)
            # Compress the range of baked shadows. Dark rotor grooves still
            # contrast with the face without multiplying two dark pigments.
            value = grey/255
            shade = .45 + .55*np.sqrt(value/(.25 + .75*value))
            rgb[:] = np.rint(target * shade[...,None])
        tinted = Image.fromarray(pixels)
    else:
        tinted = Image.new("RGBA",(4,4),coat["color"])
    images = [(filename,_dds(tinted))]
    bindings = {"txDiffuse": filename}
    if "txDetail" in slots and any(k=="useDetail" and v for k,v,*_ in source.props):
        detail = read(slots["txDetail"])
        if detail:
            bindings["txDetail"] = name+"_grain.dds"
            images.append((bindings["txDetail"],_dds(_grain(detail))))
    maps = [(k,pos,bindings.get(k,fn)) for k,pos,fn in source.maps]
    if "txDiffuse" not in slots:
        maps.append(("txDiffuse",0,filename))
    # Keep the glass, metal and interior labels used to light a reopened copy.
    return replace(source,name=source.name+"_"+name,maps=maps), images


def material(source, index, coat, read):
    """Return a new material and DDS. A masked livery keeps its own diffuse, scratches and damage."""
    name = coat_name(index, coat)
    slots = {k: fn for k, _, fn in source.maps}
    params = {k: v for k, v, *_ in source.props}
    detail = bool(params.get("useDetail") and "txDetail" in slots)
    tyre = source.shader == "ksTyres"

    # A spring can be a cylinder with gaps cut out by the diffuse alpha.
    cover = coat.get("cover") and not source.alpha_tested
    weave = garagepaint.carbon_slot(source)
    carbon = weave if not cover else None

    def diffuse(slot):
        raw = read(slots[slot]) if slot in slots and not cover else None
        return _diffuse(coat, raw, tyre=tyre)

    raw = read(slots["txDiffuse"]) if detail and not cover and "txDiffuse" in slots and carbon_skin(source) else None
    pigment = skin_pigment(raw)
    if carbon:
        thread = read(slots[carbon])
        if not thread:
            raise ValueError("Missing carbon weave texture")
        swatch = _weave(thread, coat["color"])
    elif pigment:
        detail = False
        swatch = _recolour(raw, pigment, coat["color"])
    else:
        swatch = _swatch(coat) if detail else diffuse("txDiffuse")
    slot = "txDetail" if detail else "txDiffuse"
    filename = name + ".dds"
    maps = [(k, pos, filename if k == slot else fn) for k, pos, fn in source.maps]
    if slot not in slots:
        maps.append((slot, 0, filename))
    values = _values(coat)
    if pigment or carbon:
        del values["detailUVMultiplier"]  # Keep the original carbon weave scale.
    if cover and weave == "txDetail" and "carbon" in slots.get("txNormalDetail", "").casefold():
        # A second map can still show the fibres in reflections. Keep the panel's base normals.
        values["detailNormalBlend"] = 0
    props = [(k, values.get(k, v), *rest) for k, v, *rest in source.props]
    images = [(filename, _dds(swatch))]
    if cover and weave == "txDiffuse" and "txNormal" in slots and not params.get("nmObjectSpace"):
        # Single-texture carbon can pair its diffuse with a tangent-space weave normal.
        # Only flatten a matching pair, leaving unrelated geometry normals intact.
        stem = slots["txDiffuse"].casefold().removesuffix(".dds")
        if slots["txNormal"].casefold() == stem + "_nm.dds":
            flat = name+"_flat.dds"
            maps = [(k, pos, flat if k == "txNormal" else fn) for k, pos, fn in maps]
            images.append((flat, _dds(Image.new("RGBA", (4, 4), (128, 128, 255, 255)))))
    if tyre and "txBlur" in slots:
        # AC blends to this texture as the wheel spins. Keep both normal maps and dirt intact.
        blur = name+"_blur.dds"
        maps = [(k, pos, blur if k == "txBlur" else fn) for k, pos, fn in maps]
        images.append((blur, _dds(diffuse("txBlur"))))
    if detail and cover:
        # A white diffuse with zero alpha exposes the entire paint layer.
        blank = name+"_base.dds"
        maps = [(k, pos, blank if k == "txDiffuse" else fn) for k, pos, fn in maps]
        images.append((blank, _dds(Image.new("RGBA", (4, 4), (255, 255, 255, 0)))))
    return replace(source, name=name, props=props, maps=maps), images
