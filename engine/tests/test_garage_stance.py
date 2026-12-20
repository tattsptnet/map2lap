"""Axle changes are relative to the original car and its own steering linkage."""
from pathlib import Path
import math
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30, brake_car
from app import garage, garagephysics, garagesuspension
from track import kn5


class GarageStanceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        brake_car(self.root)
        self.settings = self.root/"data/suspensions.ini"
        self.settings.write_text("[BASIC]\nCG_LOCATION=0.5\nWHEELBASE=2.565\n[FRONT]\nTYPE=DWB\nROD_LENGTH=0.1\nSTATIC_CAMBER=-1\nTOE_OUT=0.0001\n"
            "WBTYRE_BOTTOM=0,0,0\nWBTYRE_TOP=0,0.2,0\nWBCAR_STEER=.2,0,.1\nWBTYRE_STEER=0,0,.1\n"
            "[REAR]\nTYPE=AXLE\nROD_LENGTH=0.15\nSTATIC_CAMBER=0\nTOE_OUT=0\n")
        self.request = dict(model=self.root.name, front="stock", rear="stock", final="stock", skin="red",
                            stance={"F":dict(height=-25, camber=-2, toe=.5)})

    def test_visual_pose_keeps_suspension_data_and_hubs_together(self):
        original = garage.read_data(self.root)
        out = garage.install(self.ac, self.request | dict(exportMode="visual"))
        copy = self.root.parent/out["id"]
        self.assertEqual(garage.read_data(copy), original)
        for file in copy.glob("*.kn5"):
            model = kn5.read(file)
            nodes = {n.name:np.array(n.matrix).reshape(4,4) for n in model["root"].children}
            np.testing.assert_allclose(nodes["WHEEL_LF"],nodes["SUSP_LF"])
            self.assertAlmostEqual(nodes["WHEEL_LF"][3,1],.345,places=5)
            self.assertAlmostEqual(nodes["WHEEL_LR"][3,1],.32,places=5)
            self.assertLess(nodes["WHEEL_LF"][1,0],0)
            self.assertGreater(nodes["WHEEL_RF"][1,0],0)
            self.assertGreater(nodes["WHEEL_LF"][2,0],0)

    def test_physics_uses_original_steering_lever_and_only_edited_axle(self):
        original = garage.read_data(self.root)
        out = garage.install(self.ac, self.request | dict(exportMode="physics"))
        d = garage.read_data(self.root.parent/out["id"])
        self.assertEqual([k for k in d if d[k] != original[k]], ["suspensions.ini"])
        cfg = garagephysics.ini(d,"suspensions")
        self.assertEqual(cfg.getfloat("FRONT","STATIC_CAMBER"),-3)
        self.assertAlmostEqual(cfg.getfloat("FRONT","ROD_LENGTH"),.075)
        angle = math.radians(.5)
        length = math.hypot(.2+.1*math.sin(angle), .1*(1-math.cos(angle)))
        self.assertAlmostEqual(cfg.getfloat("FRONT","TOE_OUT"),.0001+length-.2)
        self.assertEqual(cfg.getfloat("REAR","ROD_LENGTH"),.15)
        self.assertEqual(garage.read_data(self.root), original)

    def test_invalid_or_unsupported_edits_fail_before_publish(self):
        edit = self.request["stance"]["F"]
        for bad in [{"X":edit},{"R":edit},{"F":{}},{"F":edit | dict(height=True)},{"F":edit | dict(camber=math.nan)},
                    {"F":edit | dict(toe=20)},{"F":edit | dict(height=-300)},{"F":edit | dict(weight=20)}]:
            with self.assertRaises(ValueError):
                garage.install(self.ac,self.request | dict(stance=bad,exportMode="physics"))
        self.assertFalse(list(self.root.parent.glob("m2l_*")))

    def test_central_front_spring_owns_the_height_when_wheel_rate_is_zero(self):
        d = garage.read_data(self.root)
        d["suspensions.ini"] = d["suspensions.ini"].replace(b"[REAR]", b"SPRING_RATE=0\n[REAR]")
        d["suspensions.ini"] += b"[HEAVE_FRONT]\nROD_LENGTH=0\nSPRING_RATE=80000\n"
        garagesuspension.apply_physics(d,self.request["stance"])
        cfg = garagephysics.ini(d,"suspensions")
        self.assertAlmostEqual(cfg.getfloat("HEAVE_FRONT","ROD_LENGTH"),-.025)
        self.assertAlmostEqual(cfg.getfloat("FRONT","ROD_LENGTH"),.1)


if __name__ == "__main__":
    unittest.main()
