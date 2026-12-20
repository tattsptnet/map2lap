"""Download the CC0 textures from ambientCG and Poly Haven that the generator uses (facades, walls, roofs, rock faces ...)
into assets/textures.

    .venv\\Scripts\\python.exe tools\\get_textures.py

Only the colour map of each is kept (<Name>_2K-JPG_Color.jpg). The Alpine song design (ALPINE) also keeps the normal
map in DirectX orientation (_NormalDX.jpg) for its multilayer ground and road, and the height and occlusion maps that
the Blender scripts in tools/data/music displace and shade with. Its rock faces and asphalt are photo scans by Poly Haven
(SCANS, https://polyhaven.com), kept under the same file names. Textures by ambientCG (https://ambientcg.com). All CC0 1.0.
The release zip already contains the colour and normal maps.
"""
import io
import json
import os
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "src"))
from app import version  # noqa: E402

DEST = os.path.join(HERE, "assets", "textures")
TEXTURES = ("Asphalt031", "Bricks108A", "Concrete034", "Grass005", "Gravel043", "Ground037", "PaintedPlaster017",
            "PavingStones151", "Plaster001", "RoofingTiles013A")
# Alpine: meadow, scree and forest floor on the ground; log, plank, rubble stone and lime plaster on the Blender
# buildings, cobbles and concrete in its pits. Its rock and asphalt are SCANS.
ALPINE = ("Grass004", "Ground112", "Ground048", "Planks037A",
          "Planks023A", "WoodSiding012", "Bricks096", "Bricks113A", "Plaster001", "PavingStones151", "Concrete034")
EXTRA = ("_NormalDX.jpg", "_Displacement.jpg", "_AmbientOcclusion.jpg")
# Photo scans of real rock faces 7 to 20 m wide, and an even asphalt 2 m wide.
SCANS = ("marble_cliff_02", "marble_cliff_04", "marble_cliff_05", "marble_cliff_06", "asphalt_pit_lane")
SCAN_MAPS = {"_Color.jpg": "Diffuse", "_NormalDX.jpg": "nor_dx"}
SCAN_URL = "https://api.polyhaven.com/files/{}"
URL = "https://ambientcg.com/get?file={}_2K-JPG.zip"


def maps(name):
    """The file endings kept from name's archive. Pure."""
    return ("_Color.jpg", *EXTRA) if name in ALPINE else ("_Color.jpg",)


def have(name):
    folder = os.path.join(DEST, name)
    return os.path.isdir(folder) and all(any(f.endswith(end) for f in os.listdir(folder)) for end in maps(name)[:2])


def fetch(url, agent="Mozilla/5.0"):
    """The body of url. agent: a generic client name unless the site is meant to know the app."""
    request = urllib.request.Request(url, headers={"User-Agent": agent})
    with urllib.request.urlopen(request, timeout=300) as response:
        return response.read()


def scan(name):
    """Download the 2K colour and normal map of a Poly Haven scan."""
    files = json.loads(fetch(SCAN_URL.format(name)))
    os.makedirs(os.path.join(DEST, name), exist_ok=True)
    for ending, kind in SCAN_MAPS.items():
        data = fetch(files[kind]["2k"]["jpg"]["url"])
        with open(os.path.join(DEST, name, f"{name}_2K-JPG{ending}"), "wb") as file:
            file.write(data)


def main():
    for name in SCANS:
        present = all(os.path.isfile(os.path.join(DEST, name, f"{name}_2K-JPG{ending}")) for ending in SCAN_MAPS)
        print(f"{name}: " + ("already there" if present else "downloading ..."), flush=True)
        if not present:
            scan(name)
    for name in dict.fromkeys(TEXTURES + ALPINE):
        if have(name):
            print(f"{name}: already there")
            continue
        print(f"{name}: downloading ...", flush=True)
        data = fetch(URL.format(name), version.USER_AGENT)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            os.makedirs(os.path.join(DEST, name), exist_ok=True)
            for member in z.namelist():
                if member.endswith(maps(name)):
                    with z.open(member) as src, open(os.path.join(DEST, name, os.path.basename(member)), "wb") as dst:
                        dst.write(src.read())
    print("Textures complete.")


if __name__ == "__main__":
    main()
