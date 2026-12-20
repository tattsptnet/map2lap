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


def brake_car(root, donor=False):
    """Build separate, non-rotating calipers and rotating discs on both axles."""
    rim_car(root, donor)
    (root/"data").mkdir(exist_ok=True)
    (root/"data/brakes.ini").write_text(
        "[HEADER]\nVERSION=1\n[DATA]\nMAX_TORQUE="+("3100" if donor else "2400")+
        "\nFRONT_SHARE="+("0.71" if donor else "0.65")+"\nHANDBRAKE_TORQUE="+("100" if donor else "800")+
        "\n[DISCS_GRAPHICS]\nDISC_LF=disc\nFRONT_MAX_GLOW=10\n"+
        ("".join(f"[TEMPS_{axle}]\nCOOL_TRANSFER=0.01\nTORQUE_K=0.9\nPERF_CURVE=(|0=0.6|500=1|)\nCOOL_SPEED_FACTOR=0.02\n"
                 for axle in ("FRONT", "REAR")) if donor else ""))
    for path in ([root/(root.name+".kn5")] if donor else root.glob("*.kn5")):
        model = kn5.read(path)
        root_node = model["root"]
        model["materials"][2].shader = "ksBrakeDisc"
        model["materials"].append(kn5.Material("Brake_Caliper", "ksPerPixel", 0, 0, 0, [], [("txDiffuse", 0, "rim.dds")]))
        for wheel in list(root_node.children):
            disc = wheel.children[1]
            if donor:
                disc.vertices = disc.vertices.copy()
                disc.vertices["pos"][:, 1:] *= 1.5
            v = np.zeros(3, kn5.VERTEX)
            v["pos"] = [(-.02, .08, .02), (.02, .13, 0), (0, .08, -.04)]
            if donor:
                v["pos"][:, 1:] *= 1.5
            v["normal"][:, 0] = 1
            caliper = kn5.Node(2, "caliper", 1, visible=1, vertices=v, indices=[0,1,2], material=3, bs_center=(0,0,0))
            root_node.children.append(kn5.Node(1, "SUSP_"+wheel.name[-2:], 1, matrix=wheel.matrix, children=[caliper]))
        kn5.write(path, [(k,v) for k,_,v in model["textures"]], model["materials"], root_node)


def suspension_colour(root, *, add_body=False):
    """Add rigid suspension parts and a door strut sharing a single texture atlas."""
    for path in root.glob("*.kn5"):
        model = kn5.read(path,bind_pose=True)
        mats = model["materials"]
        index = len(mats)
        mats.append(kn5.Material("mechanics","ksPerPixel",0,0,0,[],[]))
        for i,name in enumerate(("GEO_SPRING_LF","GEO_SPRING_RR","G_SUSP_LF_AMORT","door_shock_R_up","BRAKE_CALIPER_LF")):
            v = np.zeros(3, kn5.VERTEX)
            z = -1 if i==1 else 1
            v["pos"] = [(x+.12*i,y,z) for x,y in ((.1,.2),(.2,.2),(.2,.5))]
            v["normal"][:,2]=1
            model["root"].children.append(kn5.Node(2,name,1,visible=1,vertices=v,indices=[0,1,2],material=index,bs_center=(0,0,0)))
        if add_body:
            mats.append(kn5.Material("BodyPaint", "ksPerPixel", 0, 0, 0, [], []))
            model["root"].children.append(kn5.Node(2, "body", 1, visible=1, vertices=v.copy(),
                indices=[0, 1, 2], material=len(mats)-1, bs_center=(0, 0, 0)))
        kn5.write(path,[(k,v) for k,_,v in model["textures"]],mats,model["root"])


def engine_cars(root):
    """Add different stock and turbo engines to two local originals."""
    for folder, turbo in ((root, False), (root.parent/"car_b", True)):
        folder.mkdir(exist_ok=True)
        data = folder/"data"
        data.mkdir(exist_ok=True)
        (folder/"ui").mkdir(exist_ok=True)
        card = {"name": "Turbo B" if turbo else "BMW M3 E30",
                "powerCurve": [["0","0"],["5000","200"]], "torqueCurve": [["0","0"],["5000","300"]],
                "specs": {"weight":"1200kg","bhp":"200bhp","torque":"300Nm","topspeed":"200"}}
        (folder/"ui/ui_car.json").write_text(json.dumps(card))
        (data/"engine.ini").write_text("[HEADER]\nPOWER_CURVE=power.lut\nCOAST_CURVE=FROM_COAST_REF\n"
            f"[ENGINE_DATA]\nMINIMUM=1000\nLIMITER={6000 if turbo else 7250}\nINERTIA=0.15\n"
            "[DAMAGE]\nRPM_THRESHOLD=7500\n" + (
            "[TURBO_0]\nMAX_BOOST=1.5\nWASTEGATE=1\n[THROTTLE_RESPONSE]\nLUT=throttle_max.lut\n" if turbo else ""))
        (data/"power.lut").write_text("-250|40\n0|50\n2500|100\n5000|"+("200" if turbo else "150")+"\n8000|80\n")
        (data/"throttle.lut").write_text("0|0\n1|1\n")
        with (data/"drivetrain.ini").open("a") as out:
            out.write(f"[CLUTCH]\nMAX_TORQUE={400 if turbo else 180}\n")
        if turbo:
            (data/"ctrl_turbo0.ini").write_text("[CONTROLLER_0]\nINPUT=GAS\nLUT=(|0=0|1=1|)\n")
            (data/"throttle_max.lut").write_text("0|0\n1|1\n")
        else:
            (data/"setup.ini").write_text("[ENGINE_LIMITER]\nMIN=80\nMAX=100\nSTEP=1\n[CAMBER_LF]\nMIN=-4\n")
            with (data/"drivetrain.ini").open("a") as out:
                out.write("[AUTO_SHIFTER]\nUP=7000\nDOWN=3500\n")


def transmission_cars(root):
    """Provide two original engines and distinct gearsets for physics and browser tests."""
    engine_cars(root)
    for folder, donor in ((root, False), (root.parent/"car_b", True)):
        path = folder/"data/drivetrain.ini"
        gears = ("[GEARS]\nCOUNT=3\nGEAR_R=-3.1\nGEAR_1=3.5\nGEAR_2=2\nGEAR_3=1.2\nFINAL=4.2\n"
                 "[AUTO_SHIFTER]\nUP=5500\nDOWN=3000\n" if donor else "")
        path.write_text(gears + path.read_text() + f"[TRACTION]\nTYPE={'FWD' if donor else 'RWD'}\n"
            f"[GEARBOX]\nCHANGE_UP_TIME={100 if donor else 350}\nCHANGE_DN_TIME=200\nAUTO_CUTOFF_TIME=120\n"
            "INERTIA=0.01\nSUPPORTS_SHIFTER=1\n[AUTOBLIP]\nLEVEL=0.8\n"
            "[DIFFERENTIAL]\nPOWER=0.3\nCOAST=0.2\nPRELOAD=10\n")
    with (root/"data/tyres.ini").open("a") as out:
        out.write("[FRONT]\nRADIUS=0.28\n")
    with (root/"data/setup.ini").open("a") as out:
        out.write("[GEAR_1]\nRATIOS=gear.rto\n[FINAL_GEAR_RATIO]\nRATIOS=final.rto\n[DIFF_POWER]\nMIN=10\n")
    car = root/"data/car.ini"
    car.write_text("[HEADER]\nVERSION=1\n" + car.read_text())
    (root/"data/electronics.ini").write_text("[EDL]\nPRESENT=0\n[ABS]\nPRESENT=0\nACTIVE=0\n")
    donor = root.parent/"car_b/data"
    (donor/"electronics.ini").write_text(
        "[TRACTION_CONTROL]\nPRESENT=1\nACTIVE=1\nCURVE=traction_control.lut\n"
        "SLIP_RATIO_LIMIT=.11\nRATE_HZ=100\nMIN_SPEED_KMH=40\n"
        "[ABS]\nPRESENT=1\nACTIVE=1\nCURVE=\nSLIP_RATIO_LIMIT=.12\nRATE_HZ=150\n")
    (donor/"traction_control.lut").write_text("0|0.08\n1|0.1\n")
