"""Model-independent component discovery in the Garage. Only synthetic car geometry here."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
from app import racecarassets
from track import kn5


def group(name, *children, shift=(0, 0, 0)):
    pose = np.eye(4)
    pose[3, :3] = shift
    return kn5.Node(1, name, 1, matrix=pose.flatten(), children=list(children))


def mesh(name, *triangles):
    """An unindexed triangle list as produced by a hard edge or UV seam. Pure."""
    vertices = np.zeros(3 * len(triangles), kn5.VERTEX)
    vertices["pos"] = np.asarray(triangles).reshape(-1, 3)
    vertices["normal"][:, 1] = 1
    return kn5.Node(2, name, 1, visible=1, vertices=vertices, indices=np.arange(len(vertices), dtype='<u2'),
                    bs_center=(0, 0, 0))


TRI = [(0, 0, 0), (.1, 0, 0), (.1, .2, 0)]
BODY = [(-1, 0, 2), (1, 0, 2), (0, 1.4, -2)]


def ring(x, z, radius, half_width=.1):
    """Unlabelled cylindrical tread centred at (x, .32, z). Pure."""
    def at(t, side):
        return (x + side, .32 + radius * np.sin(t), z + radius * np.cos(t))
    halves = []
    for a, b in zip(np.arange(16) * np.pi/8, np.arange(1, 17) * np.pi/8):
        halves += [[at(a, -half_width), at(b, -half_width), at(a, half_width)],
                   [at(a, half_width), at(b, -half_width), at(b, half_width)]]
    return mesh("geometry", *halves)


class GarageAssembliesTest(unittest.TestCase):
    def preview(self, *children, showroom=True, hints=True):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "unknown.kn5")
            kn5.write(path, [], [kn5.Material("paint", "ksPerPixel", 0, 0, 0, [], [])],
                      group("car", *children))
            raw = racecarassets.geometry(path, showroom=showroom, hints=hints)
        size, = struct.unpack_from("<I", raw)
        batches = json.loads(raw[4:4+size])
        offset = 4+size
        for batch in batches:
            offset += batch["vertices"] * 32
            indices = np.frombuffer(raw, '<u4', batch["indices"], offset)
            self.assertLess(indices.max(), batch["vertices"])
            offset += batch["indices"] * 4
            if showroom:
                self.assertEqual(sum(p[0] for p in batch["pieces"]), batch["indices"])
            batch["order"] = indices.tolist()
        self.assertEqual(offset, len(raw))
        return batches

    def test_splits_disconnected_pieces_without_cutting_uv_seams_or_joining_point_contacts(self):
        # The second triangle touches the first at just one point. The last shares an edge.
        surface = mesh("one", TRI, [(0, 0, 0), (-.1, 0, 0), (0, 0, -.2)],
                       [(.1, .2, 0), (0, 0, 0), (0, .2, 0)])
        data, = self.preview(group("Door_R", surface), group("DOOR_L", mesh("one", TRI)))
        self.assertEqual([(n, role) for n, role, *_ in data["pieces"]],
                         [(6, "door_r"), (3, "door_r"), (3, "door_l")])
        self.assertEqual(data["order"], [0, 1, 2, 6, 7, 8, 3, 4, 5, 9, 10, 11])

    def test_hierarchy_beats_reused_material_names_and_hides_non_showroom_nodes(self):
        tyre = group("WHEEL_LF", group("TYRE_LF", mesh("paint", TRI)),
                     group("RIM_LF", mesh("paint", TRI)), group("RIM_BLUR_LF", mesh("off", TRI)))
        batches = self.preview(tyre, group("COCKPIT_HR", mesh("Wing", TRI)), group("COCKPIT_LR", mesh("off", TRI)),
                               group("MOTOR_HOOD", mesh("body", TRI)), group("REARE_BUMPER", mesh("body", TRI)),
                               group("FRONT_BUMPER", mesh("body", TRI)), group("WING", mesh("polymsh", TRI)))
        self.assertCountEqual([p[1] for b in batches for p in b["pieces"]],
                              ["tyres", "rims", "cockpit", "hood", "rear_bumper", "front_bumper", "rear_wing"])

    def test_shape_can_find_a_spoiler_in_a_shared_lid_in_a_transformed_car(self):
        lid = [(-.72, .7, -1.96), (.72, .7, -1.96), (0, .92, -1.45)]
        upper = [(-.64, .99, -1.99), (.64, 1, -1.99), (0, .96, -1.82)]
        for scale in (1, 1.4):
            car = group("root", mesh("shell", np.array(BODY)*scale),
                        group("REARHOOD", mesh("joined", np.array(lid)*scale, np.array(upper)*scale)),
                        shift=(2, -1, 4))
            batch, = self.preview(car)
            self.assertEqual([p[1] for p in batch["pieces"]], ["body", "trunk", "rear_wing"])
            self.assertEqual(batch["pieces"][2][2], "shape")
            self.assertEqual(batch["order"], list(range(9)))

    def test_geometry_alone_separates_panels_even_if_merged_into_one_opaque_node(self):
        triangles = [BODY,
                     [(-.9, .12, 2), (.9, .14, 2), (.7, .60, 1.48)],
                     [(-.82, .18, -1.50), (.87, .16, -2), (-.8, .8, -2)],
                     [(-.65, .56, 1.8), (.65, .56, 1.8), (0, .9, .68)],
                     [(.95, .18, .65), (.94, .18, -.7), (.75, .9, .65)],
                     [(-.95, .18, .65), (-.94, .18, -.7), (-.75, .9, .65)],
                     [(-.8, 1.15, -1.92), (.8, 1.15, -1.92), (0, 1.25, -1.76)]]
        batch, = self.preview(mesh("part1", *triangles), hints=False)
        self.assertEqual([p[1] for p in batch["pieces"]],
                         ["body", "front_bumper", "rear_bumper", "hood", "door_l", "door_r", "rear_wing"])
        self.assertTrue(all(p[2] == "shape" for p in batch["pieces"][1:]))

    def test_four_wheel_positions_and_nested_rims_need_no_node_names(self):
        wheels = [ring(x, z, radius) for x in (-.8, .8) for z in (-1.2, 1.2) for radius in (.32, .21)]
        for hints in (True, False):
            data, = self.preview(mesh("base", BODY), *wheels, hints=hints)
            self.assertEqual([p[1] for p in data["pieces"]], ["body"] + ["tyres", "rims"]*4)

    def test_rim_barrel_surrounds_the_disc_even_with_tall_sidewalls_or_large_rotors(self):
        for barrel, rotor in ((.16, .111), (.24, .18)):
            data, = self.preview(mesh("base", BODY), ring(.8, 1.2, .32), ring(.8, 1.2, barrel),
                                 ring(.8, 1.2, rotor, .032), hints=False)
            self.assertEqual([p[1] for p in data["pieces"]], ["body", "tyres", "rims", "brakes"])

    def test_conflicting_names_do_not_move_a_bumper_to_the_wrong_end(self):
        surface = mesh("rear_bumper", [(-.86, .1, 2), (.91, .2, 2), (.86, .60, 1.48)])
        data, = self.preview(mesh("base", BODY), surface)
        self.assertEqual(data["pieces"][-1][1:], ["front_bumper", "shape"])

    def test_incompatible_labels_cannot_turn_a_wing_into_a_door_or_a_bumper_into_a_tyre(self):
        surface = mesh("TYRE", [(-.86, .1, 2), (.91, .2, 2), (.86, .60, 1.48)])
        wing = mesh("DOOR_R", [(-.8, 1.15, -1.92), (.8, 1.15, -1.92), (0, 1.25, -1.76)])
        data, = self.preview(mesh("base", BODY), surface, wing)
        self.assertEqual([p[1:] for p in data["pieces"][1:]],
                         [["front_bumper", "shape"], ["rear_wing", "shape"]])

    def test_wing_takes_its_plates_and_stays_but_leaves_the_deck_and_lights(self):
        blade = [(-.8, 1.05, -1.96), (.8, 1.05, -1.96), (0, 1.16, -1.68)]
        plate = [(.805, .45, -1.98), (.805, 1.18, -1.98), (.79, .76, -1.62)]
        stay = [(.28, .76, -1.6), (.3, 1.06, -1.85), (.29, .75, -1.91)]
        deck = [(-.84, .64, -1.97), (.84, .64, -1.97), (0, .8, -1.35)]
        light = [(.72, .64, -1.97), (.8, .64, -1.97), (.76, .77, -1.9)]
        batch, = self.preview(mesh("one", BODY, blade, plate, stay, deck, light), hints=False)
        self.assertEqual([p[1] for p in batch["pieces"]],
                         ["body", "rear_wing", "rear_wing", "rear_wing", "trunk", "body"])

    def test_open_wheels_distinguish_an_unlabelled_nose_wing_from_a_road_car_lip(self):
        wheels = [ring(x, z, .32) for x in (-.88, .88) for z in (-1.2, 1.2)]
        blade = [(-.78, .14, 2), (.78, .14, 2), (0, .24, 1.59)]
        flap = [(.02, .22, 1.8), (.74, .22, 1.79), (.75, .32, 1.62)]
        fender = [(.88, .75, 1.2), (-.88, .75, 1.2), (0, .7, 1.35)]
        for hood, role in (([], "front_wing"), ([fender], "splitter")):
            batch, = self.preview(mesh("one", BODY, blade, flap, *hood), *wheels, hints=False)
            self.assertEqual(batch["pieces"][1][1:], [role, "shape"])
            if not hood:
                self.assertEqual(batch["pieces"][2][1:], [role, "shape"])

    def test_no_guessing_on_an_unlabelled_single_shell_or_degenerate_triangles(self):
        batch, = self.preview(mesh("unnamed", BODY, [(0, 0, 0)] * 3))
        self.assertEqual({q[1] for q in batch["pieces"]}, {"body"})
        self.assertEqual(len(batch["order"]), 6)

    def test_spectator_packet_stays_compact_and_in_source_order(self):
        batch, = self.preview(mesh("FRONT_BUMPER", TRI), mesh("REAR_BUMPER", TRI), showroom=False)
        self.assertNotIn("pieces", batch)
        self.assertEqual(batch["order"], list(range(6)))

    def test_inventory_compares_unnamed_treads_to_ac_pivots_and_reports_hint_only_roles(self):
        import garage_scan
        hub = group("WHEEL_LF", ring(0, 0, .32), shift=(.8, .001, 1.2))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "unknown.kn5")
            kn5.write(path, [], [kn5.Material("paint", "ksPerPixel", 0, 0, 0, [], [])],
                      group("car", mesh("base", BODY), mesh("wiper", TRI), hub))
            entry = garage_scan.scan(Path(folder))
        self.assertEqual(entry["triangles"], 34)
        self.assertEqual(entry["pieces"], 3)
        self.assertEqual(entry["shape"], {"tyres": 1})
        self.assertEqual(entry["assisted"], {"tyres": 1, "wipers": 1, "body": 1})
        self.assertAlmostEqual(entry["wheel_error_mm"]["LF"], 320, places=3)


if __name__ == "__main__":
    unittest.main()
