"""Mapped Austrian place names survive the sign stream, model export and Editor ownership."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'engine')]
import signstream
import townsigns
from app import modeldata, placement
from scenery import townsignasset
from track import make_obj, obj_to_kn5


class NamedSignTest(unittest.TestCase):
    def test_portable_place_index_deduplicates_centres_in_ac_coordinates(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'data').mkdir()
            centres = [[5., 30., 'village', 'Dürnstein']]
            for tile in (0, 1):
                signstream.write_tile(folder, '/tiles', 1, tile, 0,
                                      (None, None, None, None, townsigns.TownModels([], centres)))
            # A missing optional sign tile or one from an interrupted older build cannot stop the track export.
            (root / 'signs_1_2_0.json').write_text('{')
            townsigns.install_places(root, 1, [(0, 0), (1, 0), (2, 0), (3, 0)], root, 'AT')
            file = root / 'data/map2lap_settlements.json'
            self.assertEqual(json.loads(file.read_bytes()), {'version': 1, 'places': [[5., -30., 'village', 'Dürnstein']]})
            townsigns.install_places(root, 1, [(0, 0)], root, 'FR')
            self.assertFalse(file.exists())

    def test_artwork_is_changed_on_both_faces_around_the_exit_stripe(self):
        base = (ROOT / 'assets/traffic-signs/at-town-sign.glb').read_bytes()
        self.assertEqual(townsignasset.named_glb('Heiligenblut'), base)
        models = [modeldata.load(townsignasset.named_glb(n)) for n in ('Ferlach / Borovlje', 'Groß Sankt Florian')]
        for p, q in zip(models[0].primitives, models[1].primitives):
            np.testing.assert_array_equal(p.positions, q.positions)
            np.testing.assert_array_equal(p.indices, q.indices)
            np.testing.assert_array_equal(p.uvs, q.uvs)
        a, b = [np.asarray(Image.open(io.BytesIO(m.images[0])).convert('RGB')).astype(int) for m in models]
        for half in np.array_split(a != b, 2):
            self.assertGreater(half.sum(), 1000)
        for i, half in enumerate(np.array_split(a, 2)):
            red = (half[:,:,0] > half[:,:,1] + 70) & (half[:,:,0] > half[:,:,2] + 70)
            self.assertEqual(red.any(), i == 1)

    def test_long_and_decomposed_names(self):
        self.assertIs(townsignasset.named_glb('Scho\u0308nberg'), townsignasset.named_glb('Schönberg'))
        end = ' an der Großglockner-Hochalpenstraße'
        self.assertNotEqual(townsignasset.named_glb('Sankt Michael' + end), townsignasset.named_glb('Sankt Michael' + end + ' Süd'))
        for invalid in ('', 'A' * 256, 'A\x00B'):
            with self.assertRaises(ValueError):
                townsignasset.named_glb(invalid)

    def test_overlapping_source_roads_get_one_panel_even_at_a_tile_edge(self):
        from types import SimpleNamespace
        frame = SimpleNamespace(enu_to_geodetic=lambda x, y, z: (y, x, z), geodetic_to_enu=lambda y, x, z: (x, y, z))
        def found(frame, box, *args, **kwargs):
            roads = [(255.96, 60., 1., 0., 4., 'Heiligenblut'), (256.08, 60., 1., 0., 4., 'Heiligenblut')]
            return [r for r in roads if box[0] <= r[0] < box[2]]
        across = []
        with patch.object(townsigns, 'place', side_effect=found):
            for tile in (0, 1):
                result = townsigns.build_tile(frame, tile, 0, lambda y, x: x * 0, None, None, country='AT')
                if result:
                    across.extend(result.models)
        self.assertEqual(len(across), 1)

    def test_at_uses_two_owned_and_oriented_model_instances_others_keep_their_mesh(self):
        from types import SimpleNamespace
        frame = SimpleNamespace(enu_to_geodetic=lambda x, y, z: (y, x, z), geodetic_to_enu=lambda y, x, z: (x, y, z))
        def found(frame, box, context, md, left_hand, mapped_names=False, centres=None):
            name = 'Sankt Veit an der Glan' if mapped_names else ('Sankt Veit an der Glan',)
            return [(20., 60., 1., 0., 4., name), (80., 60., -1., 0., 4., name)]
        with patch.object(townsigns, 'place', side_effect=found), tempfile.TemporaryDirectory() as folder:
            def build(country):
                towns = signstream._towns(frame, 0, 0, lambda y, x: np.full_like(y, 15), None, None, (), False, country)
                signstream.write_tile(folder, '/tiles', 1, 0, 0, (None, None, None, None, towns))
                return json.loads(Path(folder, 'signs_1_0_0.json').read_text())['towns']
            self.assertIn('shape', build('DE'))
            sites = build('AT')['models']
            obj = make_obj.Obj(str(Path(folder, 'tile.obj')))
            count, textures = make_obj._write_town_models(obj, '0_0', sites)
            obj.close()
            self.assertEqual(count, 2 * 248)
            self.assertEqual(len(textures), 3, 'one face image per name, two shared metal paints')
            self.assertIn(modeldata.load(townsignasset.named_glb(sites[0][-1])).images[0], textures.values())
            self.assertEqual(obj.listed.kinds, ['town sign', 'town sign'])
            self.assertEqual(obj.listed.sorts, ['towns', 'towns'])
            for k, side in enumerate((1, -1)):
                self.assertEqual(obj.listed.at[k], [[20., 15., -54.5], [80., 15., -65.5]][k])
                detail = obj.listed.details[k]
                self.assertEqual(detail['town_name'], 'Sankt Veit an der Glan')
                self.assertEqual(detail['asset'], 'at-town-sign')
                np.testing.assert_allclose(placement.turning(detail['turn']) @ [0., 0., 1.], [-side, 0, 0], atol=1e-8)
            distances = set()
            for name, spans in obj.listed.meshes.items():
                self.assertEqual([owner for owner, *_ in spans], [0, 1])
                distances.add(obj_to_kn5.view(name))
            self.assertEqual(len(distances), 1, 'both panels and the visible posts fade together')
            self.assertEqual(sum(m.startswith('1WALL_') for m in obj.listed.meshes), 1)


if __name__ == '__main__':
    unittest.main()
