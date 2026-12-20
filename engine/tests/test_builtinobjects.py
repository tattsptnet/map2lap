"""Our generated scenery stays a usable, portable library, including native trees and working street lamps."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import builtinobjects, modeldata, modelmesh, objectlibrary, trackmodels, trackvariation
from app import mytracks
from scenery import treefx


class BuiltinTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "assets").mkdir()
        (self.root / "assets/builtin-objects.json").write_text('{"version":1}', encoding="utf-8")
        patch = mock.patch.object(objectlibrary, "ROOT", str(self.root))
        patch.start(); self.addCleanup(patch.stop)
        patch = mock.patch.object(mytracks, "ROOT", str(self.root))
        patch.start(); self.addCleanup(patch.stop)

    def test_catalogue_contains_all_our_trees_six_rocks_and_freestanding_furniture(self):
        items = builtinobjects.catalogue(self.root)
        entries = {m["builtin"]["name"]: m for m in items}
        self.assertTrue(set(treefx.MODELS) - set(treefx.ALPINE_TREES) <= entries.keys())
        self.assertEqual(6, sum(name.startswith("rock_") for name in entries))
        self.assertTrue({"streetlight", "polelamp", "bench", "bin", "hydrant", "stop", "giveway", "signal"} <= entries.keys())
        for item in entries.values():
            expected = ("ProbablyNotG", "CC BY 4.0") if item["category"] == "vehicle" else ("Map2Lap (zabooz)", "MIT")
            self.assertEqual(expected, (item["creator"], item["license"]))

    def test_bridge_railings_are_placeable_with_collision(self):
        items = objectlibrary.listing(query="Brückengeländer")["items"]
        self.assertEqual({"Concrete parapet", "Steel guardrail", "Red steel guardrail", "Wooden railing"}, {m["name"] for m in items})
        for item in items:
            self.assertEqual("mesh", item["collision"])
            bounds = modeldata.load(objectlibrary.original(item["id"])).bounds
            self.assertGreater(bounds[1][0] - bounds[0][0], 2.9)

    def test_library_has_wall_mounted_windows_and_threshold_mounted_doors(self):
        for kind, word, keys in (
                ("window", "Fenster", {"alpine", "casement", "sash", "cottage", "modern", "industrial", "arched"}),
                ("door", "Haustür", {"alpine_plank", "panelled", "cottage_door", "glazed_entry", "modern_entry",
                                     "double_entry", "arched_entry"})):
            with self.subTest(category=kind):
                hits = objectlibrary.listing(query=word, category=kind)["items"]
                self.assertEqual(keys, {item[f"native_{kind}"]["style"] for item in hits})
                self.assertEqual(len(keys), len(hits))
                for item in hits:
                    style = item[f"native_{kind}"]["style"]
                    self.assertIn(kind, item["name"].lower())
                    self.assertEqual((item["collision"], item["anchor"]), ("none", [0, 0, 0]))
                    source = f"assets/house-{kind}s/{style}.glb"
                    self.assertEqual(item["builtin"]["source"], source)
                    raw = (Path(__file__).resolve().parents[2] / source).read_bytes()
                    self.assertEqual(objectlibrary.original(item["id"]), raw)
                    cost = modelmesh.track_cost(modeldata.load(raw))
                    self.assertEqual(item["geometry"]["track_cost"], cost)

    def test_shopfronts_and_building_signs_are_grouped_as_placeable_models(self):
        for category, tag, count in (("shopfront", "Schaufenster", 4), ("building_sign", "Gebäudeschild", 5)):
            hits = objectlibrary.listing(query=tag, category=category)["items"]
            self.assertEqual(len(hits), count)
            for item in hits:
                self.assertEqual(item["collision"], "none")
                path = Path(__file__).resolve().parents[2] / item["builtin"]["source"]
                self.assertEqual(objectlibrary.original(item["id"]), path.read_bytes())

    def test_house_chimneys_are_placeable_and_searchable_in_their_own_category(self):
        from app import housechimneys
        hits = objectlibrary.listing(query="Schornstein", category="chimney")["items"]
        self.assertEqual({item["name"] for item in hits}, set(housechimneys.STYLES.values()))
        for item in hits:
            model = modeldata.load(objectlibrary.original(item["id"]))
            self.assertAlmostEqual(model.bounds[0][1], 0.)
            self.assertGreater(model.bounds[1][1], 1.)
            self.assertEqual(item["collision"], "none")

    def test_austrian_road_markers_have_ground_anchors_and_distinct_collision_defaults(self):
        self.assertEqual(objectlibrary.listing(query="Straßenpfosten")["total"], 4)
        catalogue = {item["builtin"]["name"]: item for item in builtinobjects.catalogue(self.root)}
        for key, height, collision in (("at-delineator", 1., "none"), ("at-snow-delineator", 2., "none"),
                                       ("at-glockner-stone", .5, "mesh"),
                                       ("at-glockner-stone-moss", .48, "mesh")):
            with self.subTest(key=key):
                item = catalogue[key]
                self.assertEqual((item["category"], item["collision"], item["anchor"]), ("prop", collision, [0, 0, 0]))
                model = modeldata.load(objectlibrary.original(item["id"]))
                self.assertAlmostEqual(model.bounds[0][1], 0.)
                self.assertAlmostEqual(model.bounds[1][1], height, places=2)
                if key.startswith("at-glockner-stone"):
                    for material in model.materials:
                        pbr = material["pbrMetallicRoughness"]
                        self.assertEqual(pbr.get("roughnessFactor", 1), 1)
                        self.assertEqual(pbr["metallicFactor"], 0)

    def test_tyrolean_statue_is_placeable_from_the_german_library_search(self):
        hits = objectlibrary.listing(query="Gams", category="prop")["items"]
        statue = next((item for item in hits if "Kreisverkehr" in item["tags"]), None)
        self.assertIsNotNone(statue)
        self.assertEqual(statue["name"], "Tyrolean Chamois – Wooden Statue")
        self.assertEqual(statue["collision"], "mesh")
        self.assertEqual(statue["anchor"], [0, 0, 0])
        model = modeldata.load(objectlibrary.original(statue["id"]))
        self.assertAlmostEqual(model.bounds[0][1], 0, places=3)

    def test_hay_bales_offer_grounded_round_tarp_and_square_stack_variants(self):
        hits = objectlibrary.listing(query="Heuballen", category="prop")["items"]
        by_key = {item["builtin"]["name"]: item for item in hits}
        self.assertEqual({key: item["name"] for key, item in by_key.items()},
                         {"at-round-hay-bale": "Round Hay Bale", "at-round-hay-bale-tarp": "Round Hay Bale with Tarp",
                          "at-square-hay-bale": "Square Hay Bale", "at-square-hay-bale-stack": "Square Hay Bales – Stack of Two"})
        heights = {}
        for key, item in by_key.items():
            self.assertEqual(item["collision"], "mesh")
            model = modeldata.load(objectlibrary.original(item["id"]))
            self.assertAlmostEqual(model.bounds[0][1], 0, places=3)
            heights[key] = model.bounds[1][1]
        self.assertGreater(heights["at-square-hay-bale-stack"], heights["at-square-hay-bale"])

    def test_cached_builtin_details_follow_the_catalogue_title(self):
        item = objectlibrary.listing(query="Gams")["items"][0]
        path = builtinobjects.folder(self.root, item["id"]) / "asset.json"
        previous = json.loads(path.read_text(encoding="utf-8"))
        previous.update(name="Tiroler Gams – Holzstatue", tags=["Tirol"])
        path.write_text(json.dumps(previous), encoding="utf-8")
        current = objectlibrary.get(item["id"])
        self.assertEqual((current["name"], current["tags"]), (item["name"], item["tags"]))

    def test_older_groups_can_still_place_the_original_giveway_package(self):
        packages = builtinobjects._packages()
        old_id = next(key for key, (meta, _) in packages.items() if meta["builtin"]["name"] == "legacy_giveway")
        self.assertNotIn(old_id, {item["id"] for item in builtinobjects.catalogue(self.root)})
        old = modeldata.load(objectlibrary.original(old_id))
        self.assertEqual(sum(len(part.indices) for part in old.primitives), 14)

    def test_each_entry_has_valid_geometry_a_preview_and_an_immutable_identity(self):
        for asset in builtinobjects.catalogue(self.root):
            with self.subTest(name=asset["name"]):
                raw = objectlibrary.original(asset["id"])
                model = modeldata.load(raw)
                self.assertGreater(sum(len(p.indices) for p in model.primitives), 0)
                self.assertEqual(asset["id"], objectlibrary.identity(asset["model"]["sha256"], asset))
                self.assertEqual(raw, objectlibrary.original(asset["id"]))
                notice = (objectlibrary._folder(asset["id"]) / "LICENSE.txt").read_text(encoding="utf-8")
                if asset.get("native_car"):
                    self.assertIn("ProbablyNotG", notice)
                    self.assertIn("creativecommons.org/licenses/by/4.0/", notice)
                else:
                    self.assertIn("Copyright (c) 2026 zabooz", notice)
                    self.assertIn("Copyright (c) 2026 TecnaGamer", notice)

    def test_all_our_parked_car_shapes_and_colours_and_all_point_fountain_forms_are_present(self):
        from scenery import parkedcars
        entries = {a["builtin"]["name"]: a for a in builtinobjects.catalogue(self.root)}
        vehicles = [a for a in entries.values() if a["category"] == "vehicle"]
        self.assertEqual(set(parkedcars.KEYS), {a["builtin"]["name"] for a in vehicles})
        for name in ("fountain", "water_trough", "drinking_fountain", "swing", "slide", "climbing_frame", "seesaw", "sandpit",
                     "football_goal", "basketball_hoop", "headstone", "grave_cross", "silo", "storage_tank", "pylon", "sub_transformer",
                     "communication_mast", "mobile_phone_mast", "tv_tower", "fuel_pump", "fuel_canopy"):
            self.assertIn(name, entries)
        for name in ("fountain", "water_trough", "drinking_fountain"):
            self.assertEqual("mesh", entries[name]["collision"])

    def test_the_larger_catalogue_remains_paged_and_searchable_by_vehicles_and_fountains(self):
        all_items, offset = [], 0
        while True:
            page = objectlibrary.listing(offset=offset, limit=40)
            all_items.extend(page["items"])
            offset += len(page["items"])
            if offset >= page["total"]:
                break
        self.assertEqual(len(builtinobjects.catalogue(self.root)), len(all_items))
        self.assertGreater(len(all_items), 100)
        self.assertEqual(40, objectlibrary.listing(category="vehicle")["total"])
        self.assertEqual([], objectlibrary.listing(category="vehicle", query="The Pacific")["items"])
        self.assertTrue(objectlibrary.listing(query="fountain")["items"])

    def test_the_alpine_designs_scanned_trees_are_no_library_objects(self):
        names = {m["builtin"]["name"] for m in builtinobjects.catalogue(self.root)}
        self.assertIn("spruce", names)
        self.assertFalse(names & set(treefx.ALPINE_TREES))

    def test_hiding_a_builtin_keeps_its_bytes_and_never_changes_an_import(self):
        item = objectlibrary.listing(query="spruce")["items"][0]
        raw = objectlibrary.original(item["id"])
        self.assertTrue(objectlibrary.remove(item["id"]))
        self.assertEqual([], objectlibrary.listing(query="spruce")["items"])
        self.assertEqual(raw, objectlibrary.original(item["id"]))

    def test_tree_package_retains_all_three_native_lods_in_addition_to_its_library_preview(self):
        item = next(m for m in builtinobjects.catalogue(self.root) if m["builtin"]["name"] == "olive")
        folder = objectlibrary._folder(item["id"])
        native = treefx.read_bin(folder / item["native_tree"]["file"])
        self.assertEqual([600, 700, 800], [lod["distance"] for lod in native["lods"]])
        self.assertEqual("none", item["collision"])

    def test_street_lamp_keeps_the_emitting_glass_and_only_the_pole_collides(self):
        item = next(m for m in builtinobjects.catalogue(self.root) if m["builtin"]["name"] == "streetlight")
        model = modeldata.load(objectlibrary.original(item["id"]))
        native, _ = modelmesh.materials(model, item["id"], trackmodels.light("prop"))
        marked = [m for m in native if any(p[0] == "m2lLamp" and p[1] == 1 for p in m.props)]
        self.assertEqual(1, len(marked))
        config = trackvariation.model_config(native)
        self.assertIn(marked[0].name, config)
        self.assertIn("[LIGHT_SERIES_...]", config)
        self.assertIn("CONDITION = NIGHT_SMOOTH", config)
        parts = modelmesh.geometry(model, item)
        ready = {"parts": parts, "definitions": model.materials, "pieces": {}}
        pieces = trackmodels._asset_pieces(ready, "mesh")
        glass_slot = next(i for i, m in enumerate(native) if m in marked)
        self.assertTrue(any(p["prefix"] == "1WALL_" for p in pieces))
        self.assertFalse(any(p["prefix"] == "1WALL_" and p["material"] == glass_slot for p in pieces))

    def test_library_and_generator_share_the_same_lamp_lighting_rule(self):
        from scenery import lamps
        from track import make_track_folder
        self.assertIn(lamps.config(["lamp_glass"], include=False), make_track_folder.EXT_CONFIG)

    def test_builtin_manifest_is_required_so_an_empty_app_library_stays_empty(self):
        (self.root / "assets/builtin-objects.json").unlink()
        self.assertEqual([], objectlibrary.listing()["items"])

    def test_a_placed_tree_keeps_native_lods_in_its_snapshot_and_adds_no_kn5_meshes(self):
        item = next(m for m in builtinobjects.catalogue(self.root) if m["builtin"]["name"] == "spruce")
        asset, meta = trackmodels.snapshot(item["id"])
        folder = trackmodels._folder(asset)
        self.assertEqual(meta["native_tree"]["bytes"], (folder / "native/model.bin").stat().st_size)
        ready = trackmodels._prepared(str(folder), asset, trackmodels._asset_stamp(folder))
        instance = {"id": "instance_" + "a" * 24, "asset": asset, "at": [10, 20, 30], "replaces": None, "collision": "none"}
        self.assertEqual([], trackmodels._instance_meshes(instance, ready))
        (self.root / "assets/builtin-objects.json").unlink()
        self.assertEqual(meta["native_tree"], trackmodels._verified(folder, asset)["native_tree"])


if __name__ == "__main__":
    unittest.main()
