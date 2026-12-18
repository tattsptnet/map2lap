"""Generate an AC point-to-point track zip from a song or a baked track.json."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from track import songtrack


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Audio file (requires ffmpeg) or baked ride JSON")
    parser.add_argument("--title", help="Track name shown in Assetto Corsa")
    parser.add_argument("--ride-project", type=Path, default=ROOT.parent / "godosurf2",
                        help="Ride generator checkout with its Bun dependencies installed")
    parser.add_argument("--godosurf", dest="ride_project", type=Path, default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    parser.add_argument("--out", type=Path, default=ROOT / "out/music/tracks", help="Directory for AC track zips")
    args = parser.parse_args()
    source = args.source.resolve()
    if not source.is_file():
        parser.error(f"Input file not found: {source}")
    bun = shutil.which("bun")
    if not bun or not (args.ride_project / "src/game/ride_loader.ts").is_file():
        parser.error("Install Bun and point --ride-project at the ride generator checkout")
    if source.suffix.lower() != ".json" and not shutil.which("ffmpeg"):
        parser.error("Audio analysis requires ffmpeg on PATH")
    bridge = ROOT / "tools/data/song_frames.ts"
    title = args.title or (source.parent.name if source.stem in ("track", "playback") else source.stem)
    try:
        frames = subprocess.run([bun, str(bridge), str(args.ride_project.resolve()), str(source)],
                                stdout=subprocess.PIPE, check=True)
        print(songtrack.build(json.loads(frames.stdout), title, args.out))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Song track build failed: {error}\n")


if __name__ == "__main__":
    main()
