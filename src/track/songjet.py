"""Space's hovering timing boards. The Blender origins are the pivots of the housing and two rotors."""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app import paths
from track import kn5, obj_to_kn5, songscenery, songstructures


# Reuse the tunnel's luminous inserts and the fan metal. The screen uses the pit wall's material.
SURFACES = {"housing": "music_arch", "A04 / Titanium blue": "music_arch",
            "A01 / Night graphite": "music_midnight", "A02 / Recessed carbon": "music_midnight",
            "rotor": "music_rotor", "accent_left": "music_magenta", "accent_right": "music_neon"}


def _lettering(label, finish=False):
    """White-on-black texture for a song title or the chequered finish ribbon."""
    font = ImageFont.truetype(str(Path(paths.FONTS, "LiberationSans-Bold.ttf")), 128)
    x, y, right, bottom = font.getbbox(label)
    # A margin keeps bilinear filtering out of the neighbouring repeat. Reserve one flag per FINISH.
    h = max(1, bottom-y)
    margin = h//5
    width = max(1, right-x)
    image = Image.new("L", (width+2*margin+(h if finish else 0), h+2*margin))
    draw = ImageDraw.Draw(image)
    draw.text((margin-x, margin-y), label, font=font, fill=255)
    if finish:
        size = h//5
        for row in range(3):
            for col in range(row % 2, 5, 2):
                u, v = width+2*margin+col*size, margin+(row+1)*size
                draw.rectangle((u, v, u+size-1, v+size-1), fill=255)
    # Preserve the physical aspect ratio even when a long title needs a smaller atlas.
    image.thumbnail((4096, 256), Image.Resampling.LANCZOS)
    return image


def _node(name, position, axes=None):
    """A local KN5 transform from a pivot and optional axes. Pure."""
    matrix = np.eye(4)
    if axes is not None:
        matrix[:3, :3] = axes
    matrix[3, :3] = position
    return kn5.Node(1, name, 1, matrix=tuple(matrix.ravel()))


def _board(role, frame, materials, pane):
    """Mount a rigid assembly on the sampled deck frame, with independent local animation pivots."""
    centre, right, up = frame
    mount = _node("M2L_JET_"+role, centre, (right, up, np.cross(right, up)))
    model = songstructures._model("jet")
    # The four objects only translate. GLB vertices are already in each object's local axes.
    objects = {model.document["nodes"][i.node]["name"]: i for i in model.instances}
    pivot = objects["body"].transform[:3, 3]
    hover = _node("M2L_HOVER_"+role, pivot)
    mount.children.append(hover)
    for name, obj in objects.items():
        parent = hover
        shift = obj.transform[:3, 3]-pivot
        if name in ("L", "R"):
            parent = _node(f"M2L_FAN_{name}_{role}", shift)
            hover.children.append(parent)
            shift = 0.
        for index in obj.primitives:
            part = model.primitives[index]
            mat = model.materials[part.material]["name"]
            screen = name == "screen"
            key = "screen" if screen else f"{name}_{index}"
            material = pane if screen else materials[SURFACES[mat]]
            mesh, = obj_to_kn5.mesh_nodes(f"nocol_jet_{key}_{role}", material, True,
                part.positions + shift, part.uvs*[1., -1.], part.indices, normals=part.normals)
            mesh.cast_shadows = 0
            mesh.transparent = int(screen)
            parent.children.append(mesh)
    return mount


def enable_start_lights(data):
    """Write the file without which AC leaves the KS_START_LIGHT_n meshes dark."""
    (data/"startinglights.ini").write_text(
        "[SETTINGS]\nEMISSIVE=255,0,0,255\nINTENSITY=2\nDIFFUSE=0.3\n", encoding="ascii")


def start_lights(data, materials):
    """Add six independent AC lamp materials and return their meshes at the start plane."""
    # The HUD has six lamps and AC divides the sequence by the number of track lights it finds.
    enable_start_lights(data)
    # Keep one small triangle per signal inside the deck at the origin. Only the
    # hologram draws the visible lenses. Shared materials would couple their colours.
    p = np.array([[0., -.10, 0.], [.01, -.10, 0.], [0., -.11, 0.]])
    uv = np.array([[0., 0.], [1., 0.], [0., 1.]])
    lamps = []
    for i in range(6):
        mesh, = obj_to_kn5.mesh_nodes(f"KS_START_LIGHT_{i}", len(materials), True,
                                       p + [i*.02, 0., 0.], uv, np.array([[0, 1, 2]]))
        mesh.cast_shadows = 0
        materials.append(songscenery._light_material(f"jet_lamp_{i}", (0., 0., 0.)))
        lamps.append(mesh)
    return lamps


def boards(extension, title, rows, circuit, materials, garages):
    """Write display masks and place a start board and, on open stages, a separate finish board."""
    _lettering(" ".join(title.split()) or "Map2Lap").save(extension/"map2lap_jet_title.png")
    _lettering("FINISH", True).save(extension/"map2lap_jet_finish.png")
    panes = {n.name: n.material for n in garages}
    centre = rows[:, 1]
    deck = songstructures.Deck(centre, rows[:, 2]-centre, 0.)
    start = deck.distance[0 if circuit else 1]
    # At the grid's front the car is just 4 m behind timing. Give the 6.47 m high
    # display another 16 m so its centre is about 14 degrees above the driver's eye.
    nodes = [_board("start", deck.frame(start+16.), materials, panes["nocol_music_pitwall_screen_cyan"])]
    if not circuit:
        nodes.append(_board("finish", deck.frame(deck.distance[-2]), materials,
                            panes["nocol_music_pitwall_screen_magenta"]))
    return nodes
