"""The Garage preview gets only complete, finite suspension hardpoints."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from app import garagesuspension


COMMON = b"""
STATIC_CAMBER=-1.25
TOE_OUT=-0.0003
ROD_LENGTH=0.1
WBCAR_BOTTOM_FRONT=.3,0,.15
WBCAR_BOTTOM_REAR=.3,0,-.15
WBTYRE_BOTTOM=0,0,0
WBCAR_STEER=.2,0,.1
WBTYRE_STEER=0,0,.1
"""
SPEC = (b"[FRONT]\nTYPE=STRUT\nSTRUT_CAR=.1,.4,0\nSTRUT_TYRE=.02,0,0\n" + COMMON
        + b"[REAR]\nTYPE=DWB\nWBCAR_TOP_FRONT=.23,.2,.1\nWBCAR_TOP_REAR=.23,.2,-.1\n"
          b"WBTYRE_TOP=0,.2,0\n" + COMMON)


class SuspensionGeometryTest(unittest.TestCase):
    def test_independent_axles_keep_ac_units_and_hardpoints(self):
        data = {"suspensions.ini": SPEC}
        axles = garagesuspension.describe(data)["suspension"]
        front = axles["front"]["geometry"]
        rear = axles["rear"]["geometry"]
        self.assertEqual(front["type"], "STRUT")
        self.assertEqual(front["strutCar"], (.1, .4, 0))
        self.assertEqual(front["strutTyre"], (.02, 0, 0))
        self.assertEqual(rear["type"], "DWB")
        self.assertEqual(rear["topRear"], (.23, .2, -.1))
        self.assertEqual(rear["top"], (0, .2, 0))
        for geometry in (front, rear):
            self.assertEqual(geometry["bottomFront"], (.3, 0, .15))
            self.assertEqual(geometry["rack"], (.2, 0, .1))
            self.assertEqual(geometry["steer"], (0, 0, .1))
            self.assertEqual(geometry["camber"], -1.25)
            self.assertEqual(geometry["toe"], -.0003)
        self.assertEqual(data["suspensions.ini"], SPEC)

    def test_missing_and_invalid_hardpoints_keep_existing_controls(self):
        for spec in (SPEC.replace(b"STRUT_TYRE", b"MISSING"), SPEC.replace(b".02,", b"nan,"),
                     SPEC.replace(b"TYPE=STRUT", b"TYPE=AXLE")):
            axles = garagesuspension.describe({"suspensions.ini": spec})["suspension"]
            self.assertNotIn("geometry", axles["front"])
            self.assertIn("height", axles["front"]["controls"])
            self.assertIn("geometry", axles["rear"])


if __name__ == "__main__":
    unittest.main()
