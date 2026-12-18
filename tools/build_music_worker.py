"""Build the Shuffle player for Windows and Proton with a locked Rust toolchain dependency graph."""
import getpass
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from pe_imports import Image, orphan_imports

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'native/musicworker'
TARGET = 'x86_64-pc-windows-gnu'
INPUTS = tuple(f'native/musicworker/{name}' for name in ('Cargo.toml', 'Cargo.lock', 'main.rs', 'windows.rs', 'radio.rs')) + (
    'tools/build_music_worker.py', 'src/bin/music-worker-LICENSES.txt', 'src/bin/music-worker.exe')


def main():
    """Build the player, verify Windows imports and paths, and refresh its release receipt."""
    home = Path.home()
    env = {**os.environ, 'RUSTFLAGS': f'--remap-path-prefix={ROOT}=. --remap-path-prefix={home}=~'}
    env['PATH'] = os.pathsep.join([str(home/'.cargo/dlltool-llvm'), env['PATH']])
    subprocess.run(['cargo', 'build', '--locked', '--release', '--target', TARGET,
                    '--target-dir', 'target'], cwd=PACKAGE, env=env, check=True)
    source = PACKAGE / 'target' / TARGET / 'release/music-worker.exe'
    raw = source.read_bytes().lower()
    for private in (getpass.getuser(), str(home), str(ROOT)):
        if any(private.lower().encode(encoding) in raw for encoding in ('utf-8', 'utf-16-le')):
            raise SystemExit('The music helper contains a private build path')
    if orphan_imports(source) or any(dll.lower().startswith(('libgcc', 'libwinpthread')) for dll, _, _ in Image(source).imports):
        raise SystemExit('Unbound imports or a compiler runtime dependency in music-worker.exe')
    dest = ROOT / 'src/bin/music-worker.exe'
    # A running Proton session can still have the old executable mapped.
    # Publish a new file without truncating the image backing that process.
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        staged = Path(tmp) / dest.name
        shutil.copyfile(source, staged)
        staged.replace(dest)
    hashes = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in INPUTS}
    dest.with_suffix('.json').write_text(json.dumps(hashes, indent=2)+'\n', encoding='utf-8')
    print(f'Music helper: {len(raw)} bytes (Windows and Linux/Proton)')


if __name__ == '__main__':
    main()
