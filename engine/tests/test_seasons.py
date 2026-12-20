"""Season selection preserves summer geometry and changes only owned TreeFX assets at Play."""
import io
import configparser
import fnmatch
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
from app import seasons, weather
from scenery import treebranches, treefx


class SeasonTest(unittest.TestCase):
    def test_play_caps_each_draw_model_after_resolving_library_and_season_aliases(self):
        from collections import Counter

        with tempfile.TemporaryDirectory() as folder:
            track = Path(folder)
            trees = track / 'extension/trees'
            trees.mkdir(parents=True)
            snapshot = 'm2l_tree_' + 'a' * 64
            for name in ('shrub', snapshot):
                treefx.write_bin(trees / (name + '.bin'), 'shrub')
            foreign = trees / 'custom.bin'
            foreign.write_bytes(b'custom model v1')
            source = '; keep the editor list and all extra CSP fields\n' + ''.join(
                f'tree: {name}.bin; pos={i}, 2, 3; angle=17; width=0.8; custom=keep\n'
                for i in range(2001) for name in (('shrub', snapshot)[i % 2], 'custom'))
            (trees / 'trees.txt').write_text(source)

            def prepared(season):
                seasons.install(track, season)
                lines = (trees / 'trees_seasonal.txt').read_text().splitlines()
                self.assertEqual(lines[0], source.splitlines()[0])
                self.assertEqual([s.partition(';')[2] for s in lines[1:]],
                                 [s.partition(';')[2] for s in source.splitlines()[1:]])
                models = [treefx.parse(line)['model'] + '.bin' for line in lines[1:]]
                self.assertLessEqual(max(Counter(models).values()), 1000)
                self.assertEqual(sorted(Counter(models).values()), [1, 1, 1000, 1000, 1000, 1000])
                self.assertEqual((trees / 'trees.txt').read_text(), source)
                return models[::2], models[1::2]

            summer, custom = prepared('summer')
            self.assertEqual(custom[0], foreign.name)
            for name in set(summer):
                self.assertEqual((trees / name).read_bytes(), treefx.bin_bytes('shrub'))
            for name in set(custom):
                self.assertEqual((trees / name).read_bytes(), foreign.read_bytes())
            winter, winter_custom = prepared('winter')
            self.assertTrue(set(winter).isdisjoint(summer))
            self.assertEqual(winter_custom, custom)
            # CSP can add baked AO to each named model. A replay of this season retains the bake.
            baked = trees / summer[1000]
            baked.write_bytes(baked.read_bytes() + b'csp bake')
            self.assertEqual(prepared('summer'), (summer, custom))
            self.assertTrue(baked.read_bytes().endswith(b'csp bake'))
            foreign.write_bytes(b'custom model v2')
            _, updated = prepared('summer')
            self.assertNotEqual(updated[1000], custom[1000])
            self.assertEqual((trees / updated[1000]).read_bytes(), foreign.read_bytes())

    def test_play_keeps_the_alpine_trees_without_spots_and_in_their_greens(self):
        import re
        import zipfile
        from track import songalpine
        placed = [treefx.placement("alpine_fir", (6.*k, 0., 0.), 0., 10., .4) for k in range(12)]
        with tempfile.TemporaryDirectory() as folder:
            track = Path(folder) / 'alpine'
            trees = track / 'extension/trees'
            trees.mkdir(parents=True)
            songalpine.write(track / 'extension', {"trees": placed})
            built = {p.name: p.read_bytes() for p in trees.glob('*.bin')}

            def listed():
                names = re.findall(r'^tree: ([^;]+);', (trees / 'trees_seasonal.txt').read_text(), re.M)
                return [trees / n for n in names]

            for season in ('summer', 'autumn', 'winter', 'summer'):
                seasons.install(track, season)
                for path in set(listed()):
                    with zipfile.ZipFile(path) as tree:
                        self.assertIn('[FAKE_SHADOW]\nSIZE=1.0\nOPACITY=0.0', tree.read('tree.ini').decode(), (season, path.name))
            self.assertEqual({p.read_bytes() for p in listed()}, set(built.values()))
            self.assertEqual({n: (trees / n).read_bytes() for n in built}, built)
            self.assertEqual(len(set(listed())), len(songalpine.TINTS))

    def test_play_replaces_dimmed_format_12_and_uses_a_new_cache_identity(self):
        import zipfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); trees = root / 'extension/trees'; trees.mkdir(parents=True)
            raw = treefx.bin_bytes('spruce')
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                files = {n: archive.read(n) for n in archive.namelist()}
            ini = files['tree.ini'].decode()
            ini = ini.replace(f'TREE_FORMAT={treefx.TREE_FORMAT}', 'TREE_FORMAT=12')
            for key in ('BRIGHTNESS', 'SPECULAR', 'REFLECTIVITY', 'SUBSCATTERING'):
                import re
                ini = re.sub(rf'(?m)^{key}=.*$', key + ('=0.5' if key == 'BRIGHTNESS' else '=0.0'), ini)
            files['tree.ini'] = ini.encode()
            source = trees / 'spruce.bin'
            with zipfile.ZipFile(source, 'w') as archive:
                for name, data in files.items():
                    archive.writestr(name, data)
            listing = 'tree: spruce.bin; pos=0, 0, 0; angle=0; size=1; width=1\n'
            (trees / 'trees.txt').write_text(listing)
            seasons.install(root)
            self.assertGreater(treefx.read_bin(source)['seasonal']['format'], 12)
            prepared = treefx.parse((trees / 'trees_seasonal.txt').read_text())
            runtime = trees / (prepared['model'] + '.bin')
            with zipfile.ZipFile(runtime) as archive:
                shading = treefx._ini(archive.read('tree.ini').decode())['SHADING']
            for key in ('BRIGHTNESS', 'SPECULAR', 'REFLECTIVITY', 'SUBSCATTERING'):
                self.assertEqual(float(shading[key]), {'BRIGHTNESS': treefx.BRIGHTNESS, 'SUBSCATTERING': 0.}.get(key, 1.))
            self.assertEqual((trees / 'trees.txt').read_text(), listing)

    def test_play_isolates_season_cache_and_preserves_baked_models_on_return(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); trees = root / 'extension/trees'; trees.mkdir(parents=True)
            treefx.write_bin(trees / 'birch.bin', 'birch')
            alias = 'm2l_tree_' + 'a' * 64
            treefx.write_bin(trees / (alias + '.bin'), 'birch')
            custom = trees / 'custom.bin'; custom.write_bytes(b'foreign tree')
            listing = '; preserve source identities and extra CSP fields\n' + ''.join(
                f'tree: {name}.bin; pos=1, 2, 3; angle=17; size=1.2; width=0.8; custom=keep\n'
                for name in ('birch', alias, 'custom'))
            (trees / 'trees.txt').write_text(listing)

            def prepared(season):
                seasons.install(root, season)
                ini = configparser.ConfigParser(strict=False)
                ini.read(root / 'extension/map2lap_seasons.ini')
                runtime = root / 'extension' / ini['TREES']['LIST_0']
                lines = runtime.read_text().splitlines()
                self.assertEqual(lines[0], listing.splitlines()[0])
                self.assertEqual(lines[-1], listing.splitlines()[-1])
                self.assertTrue(all(line.endswith('custom=keep') for line in lines[1:]))
                models = [runtime.parent / (treefx.parse(line)['model'] + '.bin') for line in lines[1:3]]
                self.assertEqual(models[0], models[1])  # aliases of the same owned species share the bake
                self.assertEqual((trees / 'trees.txt').read_text(), listing)
                return models[0]

            summer = prepared('summer')
            summer_raw = summer.read_bytes()
            winter = prepared('winter')
            self.assertNotEqual(summer.name, winter.name)
            self.assertEqual(summer.read_bytes(), summer_raw)
            self.assertEqual(treefx.read_bin(winter)['seasonal']['season'], 'winter')
            import zipfile
            with zipfile.ZipFile(summer, 'a') as archive:
                archive.writestr('csp_baked_marker', b'keep')
            baked = summer.read_bytes()
            self.assertEqual(prepared('summer'), summer)
            self.assertEqual(summer.read_bytes(), baked)
            self.assertEqual(custom.read_bytes(), b'foreign tree')

    def test_seasonal_atlases_do_not_share_texture_or_mesh_cache_names(self):
        import zipfile
        names = []
        for season in ('summer', 'winter'):
            with zipfile.ZipFile(io.BytesIO(treefx.bin_bytes('birch', season))) as archive:
                names.append(set(archive.namelist()) - {'tree.ini'})
        self.assertFalse(names[0] & names[1])

    def branched(self, name):
        """Original meshes plus crown wood, before export adds wind samples. Pure."""
        original = treefx.base_model(name)[1]
        return [treebranches.extend(name, lod, mesh, original[0], treefx) for lod, mesh in enumerate(original)]

    def test_seasons_cover_corridor_distant_and_saved_painted_ground(self):
        from app.tracknative import PREFIX
        ground = ['1ROAD_ground_0_0', '1GRASS_ground_-2_3', '1GRAVEL_ground_16_-9',
                  f'{PREFIX}region_42_3_0', 'nocol_far_3_-1_2', 'nocol_far_6_4_-3_1']
        other = ['nocol_house_0', '1ROAD_deck_0', 'nocol_tree_0', 'imported_model']
        for season in seasons.SEASONS:
            adjustments = seasons.config(season).decode().split('[MATERIAL_ADJUSTMENT_...]')[1:]
            ground_adjustments = [a for a in adjustments if 'MESHES=' in a]
            self.assertEqual(len(ground_adjustments), 2)
            for adjustment in ground_adjustments:
                selectors = next(line.split('=', 1)[1] for line in adjustment.splitlines() if line.startswith('MESHES='))
                # CSP's ? matches an arbitrary suffix, including underscores and minus signs.
                matches = lambda name: any(fnmatch.fnmatchcase(name, p.strip().replace('?', '*')) for p in selectors.split(','))
                for name in ground:
                    self.assertTrue(matches(name), (season, name))
                for name in other:
                    self.assertFalse(matches(name), (season, name))

    def test_winter_selects_roof_materials_without_facades_or_autumn_tint(self):
        for season in seasons.SEASONS:
            adjustments = seasons.config(season).decode().split('[MATERIAL_ADJUSTMENT_...]')[1:]
            roofs = [a for a in adjustments if 'MATERIALS=' in a]
            self.assertEqual(len(roofs), 1)
            roof = roofs[0]
            self.assertIn('KEY_0=seasonWinter', roof)
            self.assertNotIn('KEY_0=seasonAutumn', roof)
            selectors = next(line.split('=', 1)[1] for line in roof.splitlines() if line.startswith('MATERIALS='))
            matches = lambda name: any(fnmatch.fnmatchcase(name, p.strip().replace('?', '*')) for p in selectors.split(','))
            for kind in ('rsl', 'rsh', 'rme', 'rfl', 'fbc', 'veg', 'pol', 'sol', 'tha', 'rgl', 'grv', 'bit', 'rtl', 'cop'):
                self.assertTrue(matches(kind + '_00_1'), kind)
            for name in ('fac_00_1', 'off_00_1', 'stw_00_1', 'blk_00_1', 'glass', 'concrete', 'imported_model'):
                self.assertFalse(matches(name), name)

    def test_native_tree_tint_does_not_turn_evergreens_or_precoloured_leaves_orange(self):
        for season in seasons.SEASONS:
            ini = configparser.ConfigParser(strict=False)
            ini.read_string(seasons.config(season).decode())
            self.assertEqual(ini['TREES']['SEASON_AUTUMN_0'], '0')
            self.assertEqual(ini['TREES']['SEASON_WINTER_0'], 'M2L_SEASON_WINTER')
        self.assertIn(b'LUT=(|0=0.85|1=0.85|)', seasons.config('autumn'))  # Ground keeps its autumn adjustment.

    def test_snow_forces_winter_and_other_weather_keeps_the_selected_season(self):
        for name in ('spring', 'summer', 'autumn', 'winter'):
            self.assertEqual(seasons.resolve(weather.parse({'season': name})), name)
            self.assertEqual(seasons.resolve(weather.parse({'kind': 'snow', 'season': name})), 'winter')

    def test_old_weather_requests_keep_summer_and_unknown_seasons_are_rejected(self):
        self.assertEqual(weather.parse({})['season'], 'summer')
        for value in (None, True, 'fall', 'monsoon'):
            with self.assertRaises(ValueError):
                weather.parse({'season': value})

    def test_my_tracks_play_preserves_the_last_season_and_snow_still_forces_winter(self):
        ini = configparser.ConfigParser()
        ini['LIGHTING'] = {'__MAP2LAP_SEASON': 'autumn', '__CM_WEATHER_TYPE': '15'}
        self.assertEqual(seasons.resolve(weather.scenery_options(ini)), 'autumn')
        ini['LIGHTING']['__CM_WEATHER_TYPE'] = '10'
        self.assertEqual(seasons.resolve(weather.scenery_options(ini)), 'winter')

    def test_original_leaves_and_trunk_are_retained_and_branches_add_no_material(self):
        for name in ('broadleaf', 'birch', 'larch'):
            base_texture, before = treefx.base_model(name)
            texture, _ = treefx.model(name)
            after = self.branched(name)
            np.testing.assert_array_equal(np.asarray(base_texture), np.asarray(texture))
            for old, new in zip(before, after):
                self.assertGreater(len(new.p), len(old.p))
                for key in ('p', 'n', 'uv', 't'):
                    self.assertEqual(getattr(new, key)[:len(getattr(old, key))], getattr(old, key))
                self.assertTrue(np.isfinite(np.asarray(new.p)).all())
            loaded = treefx.read_bin(io.BytesIO(treefx.bin_bytes(name)))
            self.assertTrue(all(len(lod['parts']) == 1 for lod in loaded['lods']))

    def test_added_wood_follows_the_original_trunks_native_face_winding(self):
        for name in ('broadleaf', 'birch', 'larch'):
            base = treefx.base_model(name)[1]
            for old, mesh in zip(base, self.branched(name)):
                p, n = np.asarray(mesh.p), np.asarray(mesh.n)
                t = np.asarray(mesh.t[len(old.t):])
                faces = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
                normal = n[t].mean(axis=1)
                dot = (faces * normal).sum(axis=1)
                self.assertTrue(np.all(dot <= np.linalg.norm(faces, axis=1) * 1e-6), name)

    def test_new_trunk_leader_shares_the_original_top_ring_in_every_lod(self):
        for name in ('broadleaf', 'birch'):
            for lod, (old, mesh) in enumerate(zip(treefx.base_model(name)[1], self.branched(name))):
                t = np.asarray(mesh.t[len(old.t):])
                old_trunk_vertices = (6, 5, 4)[lod] * 4
                joined = (t.min(axis=1) < old_trunk_vertices) & (t.max(axis=1) >= len(old.p))
                self.assertTrue(joined.any(), (name, lod))

    def test_same_season_upgrades_recognized_older_geometry_versions(self):
        import zipfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); trees = root / 'extension/trees'; trees.mkdir(parents=True)
            path = trees / 'broadleaf.bin'
            raw = treefx.bin_bytes('broadleaf', 'winter')
            with zipfile.ZipFile(io.BytesIO(raw)) as source, zipfile.ZipFile(path, 'w') as target:
                for item in source.infolist():
                    data = source.read(item)
                    if item.filename == 'tree.ini':
                        data = data.replace(f'TREE_FORMAT={treefx.TREE_FORMAT}'.encode(), b'TREE_FORMAT=1')
                    target.writestr(item, data)
            self.assertEqual(treefx.read_bin(path)['seasonal']['format'], 1)
            seasons.install(root, 'winter')
            self.assertGreater(treefx.read_bin(path)['seasonal']['format'], 1)

    def test_summer_and_spring_are_green_and_autumn_leaves_have_warm_colours(self):
        for name in ('broadleaf', 'birch', 'baobab', 'larch'):
            summer = np.asarray(treefx.model(name)[0])
            for season in ('spring', 'summer'):
                np.testing.assert_array_equal(np.asarray(treefx.season_texture(name, season)), summer)
            autumn = np.asarray(treefx.season_texture(name, 'autumn'))
            np.testing.assert_array_equal(autumn[256:, 256:], summer[256:, 256:])
            selected = (summer[..., 3] > 128)
            selected[256:, 256:] = False
            self.assertGreater(autumn[..., 0][selected].mean(), autumn[..., 1][selected].mean())

    def test_winter_hides_deciduous_foliage_but_retains_bark_and_evergreen_alpha(self):
        for name in treefx.DECIDUOUS:
            original = np.asarray(treefx.model(name)[0])
            winter = np.asarray(treefx.season_texture(name, 'winter'))
            np.testing.assert_array_equal(winter[256:, 256:], original[256:, 256:])
            alpha = winter[..., 3].copy(); alpha[256:, 256:] = 0
            self.assertEqual(int(alpha.max()), 0)
        for name in ('spruce', 'pine', 'olive', 'palm', 'tropical'):
            np.testing.assert_array_equal(np.asarray(treefx.season_texture(name, 'winter'))[..., 3],
                                          np.asarray(treefx.model(name)[0])[..., 3])

    def test_play_changes_owned_model_texture_without_changing_its_geometry_or_main_track(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); trees = root / 'extension/trees'; trees.mkdir(parents=True)
            track = root / 'track.kn5'; track.write_bytes(b'unchanged track')
            path = trees / 'birch.bin'; treefx.write_bin(path, 'birch')
            before = treefx.read_bin(path)
            seasons.install(root, 'winter')
            winter = treefx.read_bin(path)
            for a, b in zip(before['lods'], winter['lods']):
                np.testing.assert_array_equal(a['parts'][0]['pos'], b['parts'][0]['pos'])
                np.testing.assert_array_equal(a['parts'][0]['indices'], b['parts'][0]['indices'])
            texture = next(iter(winter['textures'].values()))
            self.assertEqual(np.asarray(Image.open(io.BytesIO(texture)))[0, 0, 3], 0)
            canonical = treefx.canonical_model(path)
            self.assertEqual(canonical['seasonal']['season'], 'summer')
            self.assertEqual(track.read_bytes(), b'unchanged track')
            seasons.install(root, 'summer')
            restored = treefx.read_bin(path)
            self.assertEqual(restored['textures'], before['textures'])

    def test_foreign_model_with_a_known_filename_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); trees = root / 'extension/trees'; trees.mkdir(parents=True)
            foreign = trees / 'birch.bin'; foreign.write_bytes(b'foreign custom model')
            seasons.install(root, 'winter')
            self.assertEqual(foreign.read_bytes(), b'foreign custom model')

    def test_library_alias_uses_species_from_content_and_keeps_snapshot_immutable(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); trees = root / 'extension/trees'; trees.mkdir(parents=True)
            snapshot = root / 'native/model.bin'; snapshot.parent.mkdir()
            treefx.write_bin(snapshot, 'broadleaf')
            original = snapshot.read_bytes()
            alias = trees / ('m2l_tree_' + 'a' * 64 + '.bin'); alias.write_bytes(original)
            seasons.install(root, 'autumn')
            self.assertEqual(treefx.read_bin(alias)['seasonal']['season'], 'autumn')
            self.assertEqual(treefx.canonical_model(alias)['seasonal']['season'], 'summer')
            self.assertEqual(treefx.canonical_model(snapshot)['seasonal']['species'], 'broadleaf')
            self.assertEqual(snapshot.read_bytes(), original)
            ini = configparser.ConfigParser(strict=False)
            ini.read(root / 'extension/map2lap_seasons.ini')
            self.assertEqual(ini['TREES']['SEASON_AUTUMN_0'], '0')

    def test_legacy_library_snapshot_is_recognized_by_exact_geometry_and_atlas(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'model.bin'
            original = treefx.bin_bytes('birch')
            from unittest.mock import patch
            with patch.object(treefx, 'model', treefx.base_model):
                treefx.bin_bytes.cache_clear()
                legacy = treefx.bin_bytes('birch')
            treefx.bin_bytes.cache_clear()
            import zipfile
            with zipfile.ZipFile(io.BytesIO(legacy)) as source, zipfile.ZipFile(path, 'w') as target:
                for item in source.infolist():
                    data = source.read(item)
                    if item.filename == 'tree.ini':
                        data = data.split(b'\n[MAP2LAP]')[0]
                    target.writestr(item, data)
            canonical = treefx.canonical_model(path)
            self.assertEqual(canonical['seasonal']['species'], 'birch')
            self.assertEqual(len(canonical['lods'][0]['parts'][0]['pos']),
                             len(treefx.read_bin(io.BytesIO(original))['lods'][0]['parts'][0]['pos']))


if __name__ == '__main__':
    unittest.main()
