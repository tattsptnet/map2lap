"""Small original fixture for local garage tests. No game assets."""
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image

from track import kn5


def make_e30(ac):
    """Build a test car with two distinguishable detail levels and open physics under ac."""
    root = Path(ac, "content/cars/bmw_m3_e30")
    for folder in ("skins/red", "skins/blue", "ui", "sfx", "data"):
        (root / folder).mkdir(parents=True)
    (root / "ui/ui_car.json").write_text(json.dumps({"name": "BMW M3 E30", "specs": {"weight": "1200kg"}}))
    (root / "sfx/bmw_m3_e30.bank").write_bytes(b"fixture")
    (root / "sfx/GUIDs.txt").write_text("{1} bank:/bmw_m3_e30\n{2} event:/cars/bmw_m3_e30/engine_ext\n")
    for name, scale in (("bmw_m3_e30", 1), ("bmw_m3_e30_LOD_B", .5)):
        v = np.zeros(3, kn5.VERTEX)
        v["pos"] = [(-scale, 0, 0), (scale, 0, 0), (0, 1, 0)]
        v["normal"][:, 2] = 1
        face = kn5.Node(2, name, 1, visible=1, vertices=v, indices=[0, 1, 2], bs_center=(0, 0, 0))
        scene = kn5.Node(1, "car", 1, matrix=np.eye(4).flatten(), children=[face])
        kn5.write(root / (name + ".kn5"), [], [kn5.Material("paint", "ksPerPixel", 0, 0, 0, [], [])], scene)
    for name, text in {
        "car": "[BASIC]\nTOTALMASS=1275 ; with driver\nINERTIA=1.70,1.30,4.25\nGRAPHICS_OFFSET=0,-0.48,-0.065\n",
        "suspensions": ("[BASIC]\nWHEELBASE=2.565\nCG_LOCATION=0.5\n[FRONT]\nTYPE=STRUT\nTRACK=1.416\nBASEY=-0.2\n"
                        "[REAR]\nTYPE=DWB\nTRACK=1.430\nBASEY=-0.18\n"),
        "aero": "[HEADER]\nVERSION=3\n[WING_0]\nNAME=BODY\nPOSITION=0,0.2,-0.3\n",
        "drivetrain": "[GEARS]\nCOUNT=2\nGEAR_1=3.72\nGEAR_2=1\nFINAL=3.15\n",
        "tyres": "[REAR]\nRADIUS=0.30445\n",
        "engine": "[ENGINE_DATA]\nLIMITER=7250\n",
        "lods": "[LOD_0]\nFILE=bmw_m3_e30.kn5\n[LOD_1]\nFILE=bmw_m3_e30_LOD_B.kn5\n",
    }.items():
        (root / "data" / (name + ".ini")).write_text(text)
    return root


def rim_car(root, donor=False, cap=False):
    """Add two different wheel widths and an offset rim parent to the local test car."""
    root.mkdir(exist_ok=True)
    (root / "skins/red").mkdir(parents=True, exist_ok=True)
    materials = [kn5.Material("Rim", "ksPerPixel", 0, 0, 0, [], [("txDiffuse", 0, "rim.dds")]),
                 kn5.Material("Tyre", "ksTyres", 0, 0, 0, [], [("txDiffuse", 0, "rubber.dds")]),
                 kn5.Material("Disc", "ksPerPixel", 0, 0, 0, [], [])]

    def group(name, children, offset=(0, 0, 0)):
        mat = np.eye(4)
        mat[3, :3] = offset
        return kn5.Node(1, name, 1, matrix=mat.ravel(), children=children)

    def ring(name, index, width, radius, sides):
        a = np.arange(sides)*2*np.pi/sides
        v = np.zeros(2*sides, kn5.VERTEX)
        v["pos"] = [(x, radius*np.cos(t), radius*np.sin(t)) for x in (-width/2, width/2) for t in a]
        v["normal"][:, 0] = 1
        if index == 1:
            v["uv"] = [(x, t / np.pi) for x in (0,1) for t in a]
        faces = []
        for i in range(sides):
            j = (i+1) % sides
            faces.extend([i, j, j+sides, i, j+sides, i+sides])
        if not index:
            for i in range(1, sides-1):
                faces.extend([sides, sides+i, sides+i+1, 0, i+1, i])
        return kn5.Node(2, name, 1, visible=1, vertices=v, indices=faces, material=index, bs_center=(0, 0, 0))

    wheels = []
    for c in ("LF", "RF", "LR", "RR"):
        width = .30 if donor else .18 if c[1] == "F" else .23
        radius = .28 if donor else .20 if c[1] == "F" else .22
        children = [ring("rubber", 1, width+.03, radius+.08, 16), ring("disc", 2, .02, .10, 8)]
        for prefix in ("RIM_", "RIM_BLUR_"):
            rim = ring("spokes", 0, width, radius, 16 if donor else 8)
            if cap:
                # A disconnected centre on the same material and draw as the face.
                button = ring("cap", 0, .01, .045, 8)
                button.vertices["pos"][:, 0] += (.5*width+.006) * (1 if c[0] == "L" else -1)
                rim.indices += [i+len(rim.vertices) for i in button.indices]
                rim.vertices = np.concatenate([rim.vertices, button.vertices])
            children.append(group(prefix+c, [rim], (.04 if donor else .01, 0, 0)))
        wheels.append(group("WHEEL_"+c, children, (1 if c[0] == "L" else -1, .32, 1 if c[1] == "F" else -1)))
    data = BytesIO()
    Image.new("RGBA", (4, 4), "tomato" if donor else "silver").save(data, "DDS")
    tyre = BytesIO()
    pattern = Image.new("RGB", (32, 32), (95, 55, 45) if donor else (40, 40, 40))
    pattern.paste((10, 8, 6), (8, 0, 12, 32))
    pattern.save(tyre, "DDS")
    for suffix in (("",) if donor else ("", "_LOD_B")):
        kn5.write(root / (root.name+suffix+".kn5"), [("rim.dds", data.getvalue()), ("rubber.dds", tyre.getvalue())], materials, group("car", wheels))
