"""Throttle maps, independent driver aids and CSP gear limits in the staged copy."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30, transmission_cars
from app import garage as g, garagephysics as p


class ControlsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        transmission_cars(self.root)
        self.request = dict(model=self.root.name,skin="red",front="stock",rear="stock",
                            final="stock", exportMode="physics")

    def build(self, controls, **edits):
        car = g.install(self.ac, self.request | dict(controls=controls) | edits)
        draft,_ = g.serve(self.ac,"/api/garage/"+car["id"]+"/draft")
        return g.read_data(self.root.parent/car["id"]), draft

    def test_retrofit_without_any_electronics_or_donor(self):
        (self.root/"data/electronics.ini").unlink()
        edit = dict(tc=True,abs=True,tcSetup=dict(minimum=15),absSetup=dict(slip=.12))
        data,draft = self.build(edit)
        self.assertEqual(draft["controls"],edit)
        cfg = p.ini(data,"electronics")
        for section in ("TRACTION_CONTROL","ABS"):
            self.assertEqual(cfg[section]["PRESENT"],"1")
            self.assertEqual(cfg[section]["ACTIVE"],"1")
            self.assertFalse(cfg[section]["CURVE"])
        self.assertEqual(cfg.getint("TRACTION_CONTROL","MIN_SPEED_KMH"),15)
        self.assertEqual(cfg.getint("TRACTION_CONTROL","RATE_HZ"),180)
        self.assertEqual(cfg.getfloat("ABS","SLIP_RATIO_LIMIT"),.12)
        self.assertEqual(cfg.getint("ABS","RATE_HZ"),250)
        visual,draft = self.build(edit,exportMode="visual")
        self.assertNotIn("electronics.ini",visual)
        self.assertNotIn("controls",draft)

    def test_retrofit_overrides_do_not_change_the_defaults(self):
        self.build(dict(tc=True,tcSetup=dict(hz=150)))
        data,_ = self.build(dict(tc=True,abs=True,absOff=True))
        cfg = p.ini(data,"electronics")
        self.assertEqual(cfg["ABS"]["PRESENT"],"0")
        self.assertEqual(cfg["EDL"]["PRESENT"],"0")
        self.assertEqual(cfg.getint("TRACTION_CONTROL","RATE_HZ"),180)
        self.assertEqual(cfg.getint("TRACTION_CONTROL","MIN_SPEED_KMH"),30)
        for value in (False,1):
            with self.assertRaises(ValueError):
                self.build(dict(tc=value))

    def test_driver_abs_v2_keeps_channels_and_replaces_abs(self):
        path = self.root.parent/"car_b/data/electronics.ini"
        path.write_text(path.read_text().replace("[ABS]","[ABS_V2]\nCHANNELS=1"))
        data,_ = self.build(dict(abs="car_b",absSetup=dict(hz=240)))
        e = p.ini(data,"electronics")
        self.assertNotIn("ABS",e)
        self.assertEqual(e["ABS_V2"]["CHANNELS"],"1")
        self.assertEqual(e["ABS_V2"]["RATE_HZ"],"240")

    def test_driver_setup_preserves_levels_until_fixed_slip_is_requested(self):
        edit = dict(tc="car_b", tcSetup=dict(hz=135,minimum=20), abs="car_b", absSetup=dict(slip=.115))
        data,draft = self.build(edit)
        self.assertEqual(draft["controls"],edit)
        e = p.ini(data,"electronics")
        self.assertTrue(data[e["TRACTION_CONTROL"]["CURVE"]])
        self.assertEqual(e.getint("TRACTION_CONTROL","RATE_HZ"),135)
        self.assertEqual(e.getint("TRACTION_CONTROL","MIN_SPEED_KMH"),20)
        self.assertAlmostEqual(e.getfloat("ABS","SLIP_RATIO_LIMIT"),.115)
        data,_ = self.build(dict(tc="car_b",tcSetup=dict(slip=.08)))
        self.assertFalse(p.ini(data,"electronics")["TRACTION_CONTROL"]["CURVE"])
        self.assertNotIn("m2l_tc.lut",data)
        for settings in (dict(hz=True),dict(hz=0),dict(minimum=-1),dict(slip=2),dict(mode=1)):
            with self.assertRaises(ValueError):
                self.build(dict(tc="car_b",tcSetup=settings))

    def test_driver_switch_independent_of_source(self):
        stock = self.root/"data/electronics.ini"
        stock.write_text(stock.read_text().replace("=0","=1")+"RATE_HZ=200\nSLIP_RATIO_LIMIT=0.11\n")
        data,_ = self.build(dict(absOff=True,tc="car_b"))
        e = p.ini(data,"electronics")
        self.assertEqual(e["ABS"]["ACTIVE"],"0")
        self.assertEqual(e["ABS"]["PRESENT"],"0")
        self.assertEqual(e["TRACTION_CONTROL"]["ACTIVE"],"1")
        self.assertEqual(e["EDL"]["PRESENT"],"1")
        data,_ = self.build(dict(absSetup=dict(hz=250),tc="car_b",tcOff=True))
        self.assertEqual(p.ini(data,"electronics")["ABS"]["RATE_HZ"],"250")
        self.assertEqual(p.ini(data,"electronics").getint("TRACTION_CONTROL","PRESENT",fallback=0),0)
        self.assertEqual(p.ini(g.read_data(self.root),"electronics")["ABS"]["ACTIVE"],"1")

    def test_driver_aids_transfer_only_selected_sections_and_curves(self):
        sets,_ = g.serve(self.ac,"/api/garage/engines/sets")
        self.assertEqual(sets["car_b"]["tc"]["minimum"],40)
        self.assertEqual(sets["car_b"]["abs"]["hz"],150)
        self.assertIsNone(sets[self.root.name]["abs"])
        stock = g.read_data(self.root)
        data, draft = self.build({"tc":"car_b"})
        self.assertEqual(draft["controls"],{"tc":"car_b"})
        e = p.ini(data,"electronics")
        self.assertEqual(e["EDL"]["PRESENT"],"0")
        self.assertEqual(e["ABS"]["PRESENT"],"0")
        self.assertEqual(e["TRACTION_CONTROL"]["ACTIVE"],"1")
        self.assertEqual(data[e["TRACTION_CONTROL"]["CURVE"]].splitlines(),[b"0|0.08",b"1|0.1"])
        self.assertEqual(data["power.lut"],stock["power.lut"])
        data,_ = self.build({"abs":"car_b"})
        self.assertEqual(p.ini(data,"electronics")["ABS"]["PRESENT"],"1")
        self.assertNotIn("TRACTION_CONTROL",p.ini(data,"electronics"))
        visual, draft = self.build({"abs":"car_b","gears":[30,60]},exportMode="visual")
        self.assertEqual(visual,stock)
        self.assertNotIn("controls",draft)

    @patch("app.csp.inspect",return_value=dict(enabled=True,version="0.2.11"))
    def test_gear_limits_use_fitted_gearbox_and_tuned_map(self,_):
        controls = dict(tc="car_b",abs="car_b",gears=[30,55,100],pedal=25)
        data,draft = self.build(controls,engine=dict(source="car_b",torque=80),transmission=dict(source="car_b"))
        self.assertEqual(draft["controls"],controls)
        self.assertEqual(p.ini(data,"car")["HEADER"]["VERSION"],"extended-1")
        self.assertIn(b"overrideEngineTorque",data["script.lua"])
        self.assertIn(b"5000|160",data["power.lut"])
        self.assertIn(b"50|25",data["throttle.lut"])
        self.assertEqual(data["throttle.lut"],data["throttle_max.lut"])
        self.assertEqual(data["throttle.lut"].splitlines()[-1],b"100|100")
        self.assertNotIn("script.lua",g.read_data(self.root))

    def test_reject_unsafe_controls_and_protect_existing_scripts(self):
        for controls in (dict(tc="../"),dict(abs=self.root.name),dict(gears=[30]),dict(pedal=0),
                         dict(pedal=True),dict(gears=[True,80]),dict(gears=[50,101]),dict(unknown=3)):
            with self.subTest(controls),self.assertRaises(ValueError):
                self.build(controls)
        with patch("app.csp.inspect",return_value=dict(enabled=False)):
            with self.assertRaisesRegex(ValueError,"CSP"):
                self.build(dict(gears=[20,80]))
        (self.root/"data/script.lua").write_text("existing")
        with patch("app.csp.inspect",return_value=dict(enabled=True,version="0.2.11")):
            with self.assertRaisesRegex(ValueError,"script"):
                self.build(dict(gears=[20,80]))
