"""Engine swaps and edits are confined to the separate physics export."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30, engine_cars
from app import garage as g, garagephysics as p


class EngineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        engine_cars(self.root)
        self.donor = self.root.parent/"car_b"
        self.request = dict(model=self.root.name, skin="red", front="stock", rear="stock", final="stock",
                            engine=dict(source="car_b"), exportMode="physics")

    def copy(self, **options):
        request = self.request | options
        result = g.install(self.ac, request)
        self.assertEqual(g.install(self.ac, request), result)
        return self.root.parent/result["id"]

    def test_catalogue_separates_card_and_base_curves(self):
        catalogue, _ = g.serve(self.ac, "/api/garage/engines/sets")
        self.assertTrue(g.appearance(self.ac, self.root.name, "red")["engine"])
        motor = catalogue["car_b"]
        self.assertEqual(motor["curve"], [[0,50],[2500,100],[5000,200],[8000,80]])
        self.assertEqual(motor["factory"]["torque"][-1], [5000,300])
        self.assertEqual(motor["gates"], [1])
        self.assertEqual(motor["maxBoost"], 150)
        self.assertTrue(motor["controlled"])
        self.assertLessEqual(motor["maxRpm"], 7500)
        (self.donor/"data/power.lut").write_text("0|0\n0|bad")
        self.assertNotIn("car_b", g.serve(self.ac, "/api/garage/engines/sets")[0])

    def test_swap_and_tune(self):
        target, source = map(g.read_data, (self.root,self.donor))
        edit = dict(source="car_b", torque=110, points={"5000":120}, limiter=5800, boost=125)
        self.assertEqual(g.preview(self.ac,self.request | dict(engine=edit))["rpm"],5800)
        copy = self.copy(engine=edit)
        draft,_ = g.serve(self.ac,"/api/garage/"+copy.name+"/draft")
        self.assertEqual(draft["engine"],edit)
        self.assertEqual(draft["source"],self.root.name)
        data = g.read_data(copy)
        self.assertEqual(g.read_data(self.root),target)
        self.assertEqual(g.read_data(self.donor),source)
        self.assertEqual(data["power.lut"].splitlines(),[b"-250|40",b"0|50",b"2500|110",b"5000|240",b"8000|88"])
        self.assertEqual(data["ctrl_turbo0.ini"],source["ctrl_turbo0.ini"])
        self.assertEqual(data["throttle_max.lut"],source["throttle_max.lut"])
        self.assertEqual(p.ini(data,"engine").getfloat("TURBO_0","WASTEGATE"),1.25)
        self.assertEqual(p.ini(data,"engine").getint("ENGINE_DATA","LIMITER"),5800)
        self.assertEqual(p.ini(data,"setup").sections(),["CAMBER_LF"])
        self.assertEqual(p.ini(data,"drivetrain")["GEARS"],p.ini(target,"drivetrain")["GEARS"])
        self.assertLess(p.ini(data,"drivetrain").getint("AUTO_SHIFTER","UP"),5800)
        card = json.loads((copy/"ui/ui_car.json").read_text())
        self.assertNotIn("topspeed",card["specs"])
        self.assertNotIn("bhp",card["specs"])
        self.assertNotIn("powerCurve",card)

    def test_swap_cleans_stale_controllers_and_visual_export_keeps_stock(self):
        (self.root/"data/ctrl_turbo4.ini").write_text("stale")
        stock = g.read_data(self.root)
        self.assertEqual(g.read_data(self.copy(exportMode="visual")),stock)
        self.assertNotIn("ctrl_turbo4.ini",g.read_data(self.copy()))
        tuned = g.read_data(self.copy(engine=dict(source=self.root.name,torque=90)))
        self.assertIn(b"5000|135",tuned["power.lut"])
        self.assertEqual(tuned["engine.ini"],stock["engine.ini"])
        self.assertEqual(tuned["setup.ini"],stock["setup.ini"])

    def test_clutch_capacity_is_opt_in_and_only_taken_from_valid_donor(self):
        def capacity(copy):
            return p.ini(g.read_data(copy),"drivetrain").getfloat("CLUTCH","MAX_TORQUE")
        self.assertEqual(capacity(self.copy()),180)
        self.assertEqual(capacity(self.copy(engine=dict(source="car_b",clutch=True))),400)
        for edit in (dict(source="car_b",clutch=999),dict(source=self.root.name,clutch=True)):
            with self.assertRaises(ValueError):
                self.copy(engine=edit)

    def test_triple_torque_round_trip_keeps_individual_points_and_turbo_limits(self):
        edit = dict(source="car_b", torque=300, points={"2500":225,"8000":300})
        copy = self.copy(engine=edit)
        data = g.read_data(copy)
        self.assertEqual(data["power.lut"].splitlines(),[b"-250|40",b"0|50",b"2500|225",b"5000|600",b"8000|240"])
        self.assertEqual(g._draft(copy)["engine"],edit)
        self.assertEqual(data["engine.ini"],g.read_data(self.donor)["engine.ini"])
        data = data | {"engine.ini":data["engine.ini"].replace(b"MAX_BOOST=1.5",b"MAX_BOOST=2")}
        self.assertEqual(g.garageengine.describe(data)["maxBoost"],150)

    def test_invalid_engine_requests(self):
        for changes in (dict(source="../"),dict(source=self.root.name,boost=110),dict(boost=151),dict(torque=True),
                        dict(torque=301),dict(points={"5000":301}),dict(points={"3000":110}),dict(points={"0":110}),dict(points={"5000":-1}),
                        dict(limiter=1000),dict(limiter=8000),dict(files={}),dict(source="missing")):
            with self.subTest(changes), self.assertRaises((ValueError,FileNotFoundError)):
                self.copy(engine=dict(source="car_b") | changes)


if __name__ == "__main__":
    unittest.main()
