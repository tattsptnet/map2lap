"""Session-only scenery seasons and the TreeFX models and placements used by CSP."""
from collections import Counter
from functools import cache
import hashlib
import math
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.paths import ROOT
from scenery import treefx

SEASONS = ('spring', 'summer', 'autumn', 'winter')
# CSP 0.2.11 uploads 1,000 instances at a time but draws the total count on every upload.
# On dense slopes the last partial upload then draws shrubs using stale tree positions and sizes.
TREE_BATCH_SIZE = 1000
# Saved paints hide the source ground and draw tracknative's non-colliding region copies instead.
GROUND_MESHES = '1ROAD_ground_?, 1GRASS_ground_?, 1GRAVEL_ground_?, nocol_ground_m2l_?, nocol_far_?'
# Dedicated roof texture families only; office glass and concrete walls must not receive roof snow.
# Keep the Editor's isRoofMaterial selector in scene/seasons.ts in step with this list.
ROOF_KINDS = ('rsl', 'rsh', 'rme', 'rfl', 'fbc', 'veg', 'pol', 'sol', 'tha', 'rgl', 'grv', 'bit', 'rtl', 'cop')


def snowy_spot(x, z):
    """Select about three in five metre-rounded AC positions for winter cover. Mirrors the Editor shader. Pure."""
    east, south = math.floor(x + .5) % 251, math.floor(z + .5) % 251
    mixed = (31 * east + 53 * south) % 251
    return (mixed * mixed + 17 * south + 11 * east) % 251 < 151


def resolve(options):
    """Snow always uses winter scenery; otherwise honor the selected season. Pure."""
    return 'winter' if options['kind'] == 'snow' else options['season']


def config(season, tree_list=False, *, bright_snow=False):
    """Native material/TreeFX conditions, without changing global CSP settings or session date. Pure."""
    winter, autumn = (0.5 if season == 'winter' else 0), (0.85 if season == 'autumn' else 0)
    cover = bright_snow and season == 'winter'
    return f'''[CONDITION_...]
NAME=M2L_SEASON_WINTER
INPUT=ONE
LUT=(|0={winter}|1={winter}|)
LAG=0
[CONDITION_...]
NAME=M2L_SEASON_AUTUMN
INPUT=ONE
LUT=(|0={autumn}|1={autumn}|)
LAG=0
[MATERIAL_ADJUSTMENT_...]
MESHES={GROUND_MESHES}
CONDITION=M2L_SEASON_WINTER
KEY_0=seasonWinter
VALUE_0=1
OFF_VALUE_0=0
[MATERIAL_ADJUSTMENT_...]
MESHES={GROUND_MESHES}
CONDITION=M2L_SEASON_AUTUMN
KEY_0=seasonAutumn
VALUE_0=0.5
OFF_VALUE_0=0
[MATERIAL_ADJUSTMENT_...]
MATERIALS={', '.join(kind + '_?' for kind in ROOF_KINDS)}
CONDITION=M2L_SEASON_WINTER
KEY_0=seasonWinter
VALUE_0=1
OFF_VALUE_0=0
[TREES]
{'LIST_0=trees/trees_seasonal.txt' if tree_list else ''}
SEASON_WINTER_0=M2L_SEASON_WINTER
; Deciduous foliage is already coloured in its atlas. Native autumn tint also colours evergreen needles.
SEASON_AUTUMN_0=0
[SCRIPT_...]
ACTIVE={int(cover)}
SCRIPT=map2lap_snow_cover.lua
'''.encode('utf-8')


def install(track, season='summer'):
    """Prepare owned atlases and a CSP list with isolated cache names; retain source identities and placements."""
    ext = Path(track).resolve() / 'extension'
    ext.mkdir(parents=True, exist_ok=True)
    bright_snow = season == 'winter' and (Path(track) / 'data/map2lap.json').is_file()
    aliases = {}
    for path in (ext / 'trees').glob('*.bin'):
        if path.name.startswith('m2l_runtime_'):
            continue
        try:
            tree = treefx.read_bin(path)
        except ValueError:
            continue
        species = treefx.generated_species(tree)
        if not species:
            continue
        marked = tree.get('seasonal', {})
        if treefx.spotless(path):
            # A design's own trees (songalpine.write): its greens, and no dark spots that slide over the mountains. They
            # stay as built and are played in their own season; another season's model leaves the spots out as well.
            raw = path.read_bytes()
            if marked.get('season') == season:
                name = f'm2l_runtime_{path.stem}_{hashlib.sha256(raw).hexdigest()[:16]}.bin'
            else:
                name = treefx.runtime_name(species, season, bright_snow=bright_snow)[:-4] + '_spotless.bin'
                raw = None
            runtime = path.with_name(name)
            if not runtime.exists():
                _replace(runtime, raw or treefx.without_spots(treefx.bin_bytes(species, season, bright_snow=bright_snow)))
            aliases[path] = runtime
            continue
        runtime = path.with_name(treefx.runtime_name(species, season, bright_snow=bright_snow))
        # CSP writes baked AO into these files. Returning to a season keeps its bake;
        # a different generated payload gets a new name without deleting global caches.
        if not runtime.exists():
            _replace(runtime, treefx.bin_bytes(species, season, bright_snow=bright_snow))
        aliases[path] = runtime
        if marked.get('season') == season and marked.get('format') == treefx.model_format(species):
            continue                         # CSP may have added AO/cache data; retain it for the same season.
        _replace(path, treefx.bin_bytes(species, season))
    listing = ext / 'trees/trees.txt'
    if listing.is_file():
        raw = runtime_list(listing.parent, listing.read_text(encoding='utf-8-sig'), aliases).encode('utf-8')
        _write(ext / 'trees/trees_seasonal.txt', raw)
    if bright_snow:
        from app import balesnow
        bales = balesnow.prepare(ext.parent)
        cover = (Path(ROOT) / 'assets/weather/snow_cover.lua').read_bytes()
        cover = cover.replace(b'__HAS_BALES__', b'true' if bales else b'false')
        cover = cover.replace(b'__ROOF_KINDS__', ' '.join(ROOF_KINDS).encode())
        paved = _paved_regions(Path(track))
        paved_file = ext / 'map2lap_snow_paved.txt'
        if paved or paved_file.exists():
            _write(paved_file, paved)
        _write(ext / 'map2lap_snow_cover.lua', cover.replace(b'__SNOW_WHITE_GAIN__', str(treefx.SNOW_WHITE_GAIN).encode()))
    from app import parkedmodels
    cars = parkedmodels.seasonal_script(ext.parent, season == 'winter')
    if cars is not None:
        _write(ext / parkedmodels.SCRIPT, cars)
    _write(ext / 'map2lap_seasons.ini', config(season, listing.is_file(), bright_snow=bright_snow))


def _paved_regions(track):
    """Identify painted copies of paved ground by the source mesh index in their generated names."""
    from app import tracknative, trackview

    if not (track / tracknative.SOURCE_FILE).is_file():
        return b''
    model = track / (track.name + '.kn5')
    meshes = trackview._scan(str(model), trackview._revision(model.stat()))['meshes']
    regions = {int(mesh['name'].split('_')[4]) for mesh in meshes
               if mesh['name'].startswith('nocol_ground_m2l_region_') and mesh['name'].split('_')[4].isdigit()}
    return ' '.join(str(i) for i in sorted(regions) if i < len(meshes)
                    and meshes[i]['name'].startswith('1ROAD_ground_')).encode()


def runtime_list(folder, source, aliases):
    """Prepare bounded CSP model groups in folder from source lines and seasonal filename aliases."""
    counts = Counter()
    seasonal_models = set(aliases.values())

    @cache
    def model(filename):
        """Resolve a local placement model and its chosen season once per source filename."""
        path = (folder / filename.replace('\\', '/')).resolve()
        if path in aliases:
            return aliases[path], aliases[path].name
        if path.suffix.lower() == '.bin' and path.is_relative_to(folder) and path.is_file():
            return path, filename
        return None, filename

    @cache
    def batch_prefix(path):
        """A stable cache identity for copies of this model, including custom models replaced in place."""
        if path in seasonal_models:
            return path.stem
        digest = hashlib.sha256(path.relative_to(folder).as_posix().encode() + b'\0')
        digest.update(path.read_bytes())
        return 'm2l_runtime_batch_' + digest.hexdigest()

    @cache
    def batch(path, index):
        """Publish a complete copy before referencing it and retain any bake CSP has already added."""
        target = folder / f'{batch_prefix(path)}_g{index}.bin'
        if not target.exists():
            _replace(target, path.read_bytes())
        return target.name

    lines = []
    for line in source.splitlines(keepends=True):
        if line.lstrip().startswith('tree:'):
            head, sep, tail = line.partition(';')
            prefix, _, filename = head.partition(':')
            filename = filename.strip()
            path, name = model(filename)
            if path is not None:
                # Count the resolved model: generator trees and library snapshots can share one seasonal bake.
                index = counts[path] // TREE_BATCH_SIZE
                counts[path] += 1
                if index:
                    name = batch(path, index)
                if name != filename:
                    line = prefix + ': ' + name + sep + tail
        lines.append(line)
    return ''.join(lines)


def _replace(path, raw):
    """Publish raw bytes atomically so an interrupted Play cannot leave a partial model or list."""
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
    try:
        temporary.write_bytes(raw)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _write(ini, raw):
    """Write a generated session file only when its contents change."""
    if not ini.exists() or ini.read_bytes() != raw:
        _replace(ini, raw)
