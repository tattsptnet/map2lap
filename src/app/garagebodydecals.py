"""Flat lettering and emblems projected onto individual paint regions of a staged car."""
from dataclasses import replace
from io import BytesIO
import math

import numpy as np
from PIL import Image

from app import garagecoats, garagesidewall
from track import kn5


def _design(d):
    """Check the shared lettering and emblem controls using the tyre artwork rules."""
    if not isinstance(d, dict):
        raise ValueError("Invalid decal")
    keys = ("symbol", "image", "text", "ink", "letterHeight", "letterSpacing", "symbolInk")
    fields = {k:d[k] for k in keys if k in d}
    design = garagesidewall.validate({"text":"", "ink":"#FFFFFF", **fields, "style":"letters",
                                      "repeat":1, "width":1, "stripe":"#FFFFFF"})
    if not design["text"].strip() and design["symbol"] == "none":
        raise ValueError("Choose a symbol or enter lettering")
    return design


def validate(decals):
    """Check projector poses in car space and the artwork saved with them."""
    # Each placement adds a draw call and a separate mip chain on every LOD.
    if not isinstance(decals, list) or not 1 <= len(decals) <= 32:
        raise ValueError("Choose up to 32 body decals")
    for d in decals:
        if not isinstance(d, dict) or d.keys() - {"region","point","normal","right","size","angle","symbol",
                                                  "image","text","ink","letterHeight","letterSpacing","symbolInk"}:
            raise ValueError("Invalid decal")
        if not (type(d.get("region")) is int and d["region"] >= 0
                and type(d.get("size")) is int and 20 <= d["size"] <= 2000
                and type(d.get("angle")) is int and -180 <= d["angle"] <= 180):
            raise ValueError("Invalid decal placement")
        for key in ("point", "normal", "right"):
            v = d.get(key)
            if not isinstance(v, list) or len(v) != 3 or not all(type(x) in (float,int) and -100 < x < 100 for x in v):
                raise ValueError("Invalid decal coordinates")
        axes = np.array([d["normal"], d["right"]])
        if not np.allclose(axes @ axes.T, np.eye(2), atol=.001):
            raise ValueError("Invalid decal orientation")
        design = _design(d)
        if "image" in d and design["symbol"] != "upload":
            raise ValueError("Unexpected decal image")
    return decals


def artwork(d):
    """Lay out a horizontal logo and lettering, preserving the logo aspect ratio."""
    design = _design(d)
    logo = garagesidewall._emblem(design) if design["symbol"] != "none" else None
    if not design["text"].strip():
        return logo
    mask, _ = garagesidewall._text(design["text"], design.get("letterSpacing", 0))
    h = max(1, round(mask.height*design.get("letterHeight",100)/100))
    text = Image.new("RGBA", (mask.width,h), design["ink"])
    text.putalpha(mask.resize(text.size, Image.Resampling.LANCZOS))
    if not logo:
        return text
    # Fit even a panoramic upload into the text line without upscaling a thin strip beyond GPU limits.
    scale = min(h/logo.height, max(h, logo.width)/logo.width)
    logo = logo.resize((max(1,round(logo.width*scale)), max(1,round(logo.height*scale))), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (logo.width+h//4+text.width,h))
    out.paste(logo,(0,(h-logo.height)//2))
    out.paste(text,(out.width-text.width,0))
    return out


def preview(request):
    """Rasterise the same artwork used for AC, before projection."""
    stream = BytesIO()
    artwork(request).save(stream, "PNG", compress_level=1)
    return stream.getvalue()


def _clip(triangle):
    """Clip the projector-space triangle, interpolating local KN5 attributes along each cut. Pure."""
    polygon = list(triangle)
    for axis in range(3):
        for sign in (-1,1):
            if not polygon:
                return
            a = polygon[-1]
            clipped = []
            for b in polygon:
                da, db = sign*a[axis]-.5, sign*b[axis]-.5
                if da*db < 0:
                    clipped.append(a+(b-a)*(da/(da-db)))
                if db <= 0:
                    clipped.append(b)
                a = b
            polygon = clipped
    for i in range(2,len(polygon)):
        yield polygon[0], polygon[i-1], polygon[i]


def _project(node, vertices, ids, d, image, lift):
    """Bound decal depth to shallow curves and reject back-facing triangles. Pure."""
    n, r = np.array(d["normal"]), np.array(d["right"])
    theta = math.radians(d["angle"])
    right = math.cos(theta)*r + math.sin(theta)*np.cross(n,r)
    size = d["size"]/1000
    w, h = np.array(image.size)*size/max(image.size)
    axes = np.column_stack((right, np.cross(n,right), n))
    xyz = (vertices[:,:3]-d["point"])@axes / (w,h,max(.04,size*.4))
    mask = ids>0
    faces = node.indices.reshape(-1,3)[mask]
    corners = xyz[faces]
    lo, hi = corners.min(axis=1), corners.max(axis=1)
    facing = vertices[faces,3:6].mean(axis=1)@n > .15
    hits = facing & ((lo <= .5) & (hi >= -.5)).all(axis=1)
    faces = faces[hits]
    if not len(faces):
        return None, False
    anchored = np.any(ids[mask][hits] == d["region"]+1)
    v = node.vertices
    triangles = np.column_stack((xyz, v["pos"], v["normal"], v["tangent"]))[faces]
    inside = (np.abs(triangles[:,:,:3]) <= .5).all(axis=(1,2))
    parts = [triangles[inside].reshape(-1,12)]
    parts.extend(clip for tri in triangles[~inside] for clip in _clip(tri))
    rows = np.vstack(parts)
    result = np.zeros(len(rows), kn5.VERTEX)
    result["normal"] = rows[:,6:9]/np.maximum(np.linalg.norm(rows[:,6:9],axis=1,keepdims=True),1e-8)
    result["pos"] = rows[:,3:6]+result["normal"]*lift
    result["tangent"] = rows[:,9:12]
    result["uv"] = np.clip(.5+rows[:,:2]*(1,-1),0,1)
    return result, anchored


def append(groups, nodes, materials, images, splits, designs, labels, main):
    """Attach ink to the original panel parent, even when paint has split the mesh."""
    values = dict(ksAmbient=.45,ksDiffuse=.55,ksSpecular=.1,ksSpecularEXP=30,ksEmissive=0,ksAlphaRef=.5)
    props = [(k,v,(0,0),(0,0,0),(0,0,0,0)) for k,v in values.items()]
    for i, d in enumerate(designs):
        image = artwork(d)
        # Separate overlapping prints in placement order by fractions of a millimetre.
        lift = .0006+i*.00006
        count = 0
        anchored = False
        for key, parts in labels.items():
            for node, ids, (vertices,_,_) in zip(nodes[key],parts,groups[key],strict=True):
                if node.cls != 2 or not ids.any():
                    continue
                ink, hit = _project(node,vertices,ids,d,image,lift)
                anchored |= hit
                if ink is None:
                    continue
                for start in range(0,len(ink),65535):
                    chunk = ink[start:start+65535]
                    overlay = replace(node,name=f"M2L_Decal_{i}_{count}",material=len(materials),cast_shadows=0,
                                      vertices=chunk,indices=np.arange(len(chunk)),children=[],bs_radius=node.bs_radius+lift)
                    splits.setdefault(id(node),[node]).append(overlay)
                    count += 1
        if main and not (count and anchored):
            raise ValueError("Place the decal on a painted body panel")
        if count:
            name = f"M2LP_Decal_{i}"
            materials.append(kn5.Material(name,"ksPerPixelAT",0,1,0,props,[("txDiffuse",0,name+".dds")]))
            images.append((name+".dds",garagecoats._dds(image)))
