"""Import every installed stock Kunos layout (app/kunosimport) into a scratch AC folder and report what came out: time, KN5 size,
objects, walls going with an object, walls left to the track, Editor index meshes, the start place. The real AC folder is only
read: the scratch folder links its Kunos track folders and CSP's track configs, and each import is deleted after its line.

    python tools/kunos_import_check.py                      # every installed layout
    python tools/kunos_import_check.py ks_vallelunga magione  # only these Kunos folders
    python tools/kunos_import_check.py --keep                 # leave the imports in out/kunos-import-check
"""
import argparse
import os
import shutil
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from app import kunosimport, kunostracks, mytracks, settings, trackview  # noqa: E402
from track import kunosobjects  # noqa: E402


def _scratch(ac, root, folders):
    """A scratch AC folder at root whose content/tracks link the Kunos folders of ac, with CSP's track configs."""
    shutil.rmtree(root, ignore_errors=True)
    (root / "content/tracks").mkdir(parents=True)
    for folder in folders:
        (root / "content/tracks" / folder).symlink_to(Path(ac, "content/tracks", folder), target_is_directory=True)
    config = Path(ac, "extension/config/tracks")
    if config.is_dir():
        (root / "extension/config").mkdir(parents=True)
        (root / "extension/config/tracks").symlink_to(config, target_is_directory=True)


def _report(scratch, folder, layout, keep):
    """One line for the import of folder/layout into scratch."""
    started = time.time()
    try:
        result = kunosimport.run(str(scratch), folder, layout)
    except Exception as error:      # (a report: every layout gets its line)
        return f"{folder}/{layout or '-'}: FAILED {type(error).__name__}: {error}"
    seconds = time.time() - started
    name = result["name"]
    path = trackview.kn5_path(str(scratch), name)
    entry = (trackview.list_of(path) or {}).get(kunosobjects.KIND, {"kinds": [], "parents": []})
    kinds = entry["kinds"]
    walls = [p for k, p in zip(kinds, entry["parents"]) if k == kunosobjects.WALL_KIND]
    index = trackview.index(str(scratch), name)
    owned = sum(p >= 0 for p in walls)
    line = (f"{folder}/{layout or '-'}: {seconds:.1f} s, {os.path.getsize(path) / 1e6:.0f} MB, "
            f"{kinds.count(kunosobjects.KIND)} objects ({sum(len(f) > 1 for k, f in zip(kinds, entry['faces']) if k == kunosobjects.KIND)} "
            f"of several meshes), {kinds.count(kunosobjects.GROUND_KIND)} ground, walls {owned} with an object / {len(walls) - owned} of their own, "
            f"{len(index['meshes'])} index meshes, start {'yes' if index['start'] else 'NO'}")
    if not keep:
        shutil.rmtree(Path(scratch, "content/tracks", name))
    return line


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", nargs="*", help="Kunos track folders (default: all of kunostracks.LAYOUTS)")
    parser.add_argument("--ac", help="AC folder (default: the page's setting)")
    parser.add_argument("--keep", action="store_true", help="keep the imports in the scratch folder")
    args = parser.parse_args()
    ac = args.ac or settings.ac_path()
    folders = [f for f in (args.folders or kunostracks.LAYOUTS) if Path(ac, "content/tracks", f).is_dir()]
    scratch = Path(mytracks.ROOT, "out", "kunos-import-check")
    _scratch(ac, scratch, folders)
    failed = 0
    with mock.patch.object(mytracks, "ROOT", str(scratch)):     # (free names are looked for in the scratch folder only)
        for folder in folders:
            for layout in kunostracks.LAYOUTS[folder]:
                if not kunostracks.entry(str(scratch), folder, layout):
                    print(f"{folder}/{layout or '-'}: not installed")
                    continue
                line = _report(scratch, folder, layout, args.keep)
                failed += "FAILED" in line        # (start NO is a layout without a grid: Touristenfahrten)
                print(line, flush=True)
    if not args.keep:
        shutil.rmtree(scratch, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
