"""Small original fixture for local garage tests. No game assets."""
import json
from pathlib import Path

import numpy as np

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
        "suspensions": "[BASIC]\nWHEELBASE=2.565\nCG_LOCATION=0.5\n[FRONT]\nBASEY=-0.2\n[REAR]\nBASEY=-0.18\n",
        "aero": "[HEADER]\nVERSION=3\n[WING_0]\nNAME=BODY\nPOSITION=0,0.2,-0.3\n",
        "drivetrain": "[GEARS]\nCOUNT=2\nGEAR_1=3.72\nGEAR_2=1\nFINAL=3.15\n",
        "tyres": "[REAR]\nRADIUS=0.30445\n",
        "engine": "[ENGINE_DATA]\nLIMITER=7250\n",
        "lods": "[LOD_0]\nFILE=bmw_m3_e30.kn5\n[LOD_1]\nFILE=bmw_m3_e30_LOD_B.kn5\n",
    }.items():
        (root / "data" / (name + ".ini")).write_text(text)
    return root
