"""Suspension suggestions are axle-specific and preserve the original setup."""
from copy import deepcopy
from pathlib import Path
import math
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from app import garagetuning


def row(rate, *steps):
    return dict(rate=rate, steps=list(steps))


def axle():
    return dict(mass=500, central=False, compression=160, rebound=-20,
                **row(50), bars=row(0), travel=dict(PACKER_RANGE=row(140), BUMP_STOP_RATE=row(60)),
                dampers=dict(DAMP_BUMP=row(3200), DAMP_REBOUND=row(5200),
                             DAMP_FAST_BUMP=row(1100), DAMP_FAST_REBOUND=row(1600)))


def context(**changes):
    return dict(axle="F", wheelbase=2.5, totalMass=1200, cgHeight=.5,
                unsprung=45, tyreRate=275000, tyreDamp=500) | changes


class TuningTest(unittest.TestCase):
    def test_dynamic_inputs_use_active_compound_height_and_ac_hub_conventions(self):
        data = {"car.ini":b"[BASIC]\nTOTALMASS=1200\n",
                "suspensions.ini":b"[BASIC]\nCG_LOCATION=.4\nWHEELBASE=2.5\n"
                                  b"[FRONT]\nTYPE=STRUT\nBASEY=-.15\nHUB_MASS=50\n"
                                  b"[REAR]\nTYPE=AXLE\nBASEY=-.2\nHUB_MASS=120\n",
                "tyres.ini":b"[COMPOUND_DEFAULT]\nINDEX=1\n[FRONT]\nRATE=99999\n"
                            b"[FRONT_1]\nRADIUS=.31\nRATE=250000\nDAMP=550\n"
                            b"[REAR_1]\nRADIUS=.35\nRATE=275000\nDAMP=650\n"}
        stock = {"F":axle(), "R":axle()}
        loads = garagetuning.dynamics(data, stock, {"F":10, "R":-20})
        self.assertEqual(loads["F"]["unsprung"], 40)
        self.assertEqual(loads["R"]["unsprung"], 60)
        self.assertEqual(loads["F"]["tyreRate"], 250000)
        self.assertEqual(loads["R"]["tyreDamp"], 650)
        self.assertAlmostEqual(loads["F"]["cgHeight"], .4*.45+.6*.57)
        self.assertEqual(loads["R"]["cgHeight"], loads["F"]["cgHeight"])
        self.assertEqual(garagetuning.dynamics({}, stock, {}), {})

    def test_acceleration_loads_rear_and_braking_loads_front(self):
        stock = dict(axle(), compression=95)
        for key in ("F", "R"):
            drive = context(axle=key, accelG=1, brakeG=0)
            brake = context(axle=key, accelG=0, brakeG=1)
            a = garagetuning.tuning(stock, stock, dynamics=drive)["SPRING_RATE"]
            b = garagetuning.tuning(stock, stock, dynamics=brake)["SPRING_RATE"]
            loaded, unloaded = (b, a) if key == "F" else (a, b)
            self.assertGreater(loaded["street"], unloaded["street"])
            self.assertLess((500+1200*.5/2.5)*9.81/2/loaded["street"], 95)

    def test_rebound_and_packer_can_limit_available_stroke(self):
        short = dict(axle(), rebound=40)
        raised = garagetuning.tuning(short, short, dynamics=context(accelG=.5))
        self.assertLessEqual(raised["SPRING_RATE"]["race"], (500-.5*1200*.5/2.5)*9.81/2/40)
        standard = axle()
        narrow = dict(standard, travel={"PACKER_RANGE":row(90),"BUMP_STOP_RATE":row(60)})
        first = garagetuning.tuning(standard, standard, dynamics=context())
        second = garagetuning.tuning(standard, narrow, dynamics=context())
        self.assertGreater(second["SPRING_RATE"]["street"], first["SPRING_RATE"]["street"])

    def test_faster_wheel_motion_uses_unsprung_mass_and_tyre_damping(self):
        stock = axle()
        def fast(**changes):
            return garagetuning.tuning(stock, stock, dynamics=context(**changes))["DAMP_FAST_BUMP"]["sport"]
        self.assertGreater(fast(unsprung=65), fast())
        self.assertGreater(fast(tyreRate=350000), fast())
        self.assertLess(fast(tyreDamp=900), fast())

    def test_dynamic_suggestions_do_not_move_manual_controls(self):
        stock = axle()
        base = garagetuning.tuning(stock, stock)
        for partial in ({}, context(unsprung=None), context(wheelbase=0), context(tyreRate=math.nan)):
            self.assertEqual(base, garagetuning.tuning(stock, stock, dynamics=partial))
        tuned = garagetuning.tuning(stock, stock, dynamics=context())
        for field, info in tuned.items():
            self.assertEqual(info["min"], base[field]["min"])
            self.assertEqual(info["max"], base[field]["max"])
            for value in info.values():
                self.assertTrue(info["min"] <= value <= info["max"])

    def test_dynamic_packer_respects_remaining_compression_after_lowering(self):
        stock = axle()
        packer = garagetuning.tuning(stock, stock, drop=150, dynamics=context())["PACKER_RANGE"]
        for mode in ("street","sport","race"):
            self.assertLessEqual(packer[mode], 10)

    def test_both_ends_leave_some_reserve_if_dynamic_travel_is_feasible(self):
        stock = dict(axle(), rebound=40)
        spring = garagetuning.tuning(stock, stock, dynamics=context(accelG=.5))["SPRING_RATE"]
        self.assertGreater((500-.5*1200*.5/2.5)*9.81/2/spring["race"], 40)
        self.assertLess((500+1200*.5/2.5)*9.81/2/spring["street"], 160)

    def test_conflicting_loads_do_not_introduce_bottoming(self):
        stock = dict(axle(), rebound=25, compression=65)
        spring = garagetuning.tuning(stock, stock, dynamics=context())["SPRING_RATE"]
        self.assertLess((500+1200*.5/2.5)*9.81/2/spring["street"], 65)

    def test_fixed_components_have_ranges_and_profiles(self):
        stock = axle()
        original = deepcopy(stock)
        settings = garagetuning.tuning(stock, stock)
        self.assertEqual(stock, original)
        rows = dict(SPRING_RATE=stock, ARB=stock["bars"], **stock["travel"], **stock["dampers"])
        self.assertEqual(set(settings), set(rows))
        for field, values in settings.items():
            self.assertEqual(set(values), {"min","street","sport","race","max"})
            self.assertGreaterEqual(values["min"], 0)
            self.assertGreater(values["max"], values["min"])
            for value in [rows[field]["rate"], *values.values()]:
                self.assertTrue(values["min"] <= value <= values["max"])
        for field in ("SPRING_RATE", *stock["dampers"]):
            self.assertLess(settings[field]["street"], settings[field]["sport"])
            self.assertLess(settings[field]["sport"], settings[field]["race"])
        self.assertEqual(settings["ARB"]["race"], 0)
        self.assertGreater(settings["SPRING_RATE"]["min"], 0)

    def test_fitted_rows_with_real_clicks_and_partial_donor(self):
        stock = axle()
        fitted = dict(**row(65, 12, 180), bars=row(14, 8, 200),
                      dampers={"DAMP_BUMP":row(4000, 0, 15000)})
        settings = garagetuning.tuning(stock, fitted)
        self.assertEqual(set(settings), {"SPRING_RATE","ARB","DAMP_BUMP"})
        for key, low, high in (("SPRING_RATE",12,180),("ARB",8,200),("DAMP_BUMP",0,15000)):
            self.assertLessEqual(settings[key]["min"], low)
            self.assertGreaterEqual(settings[key]["max"], high)

    def test_more_mass_and_shorter_stroke_require_more_support(self):
        stock = axle()
        fitted = {k:v for k,v in stock.items() if k not in ("mass","compression","rebound")}
        base = garagetuning.tuning(stock, fitted)
        heavy = garagetuning.tuning(dict(stock,mass=700), fitted)
        lower = garagetuning.tuning(stock, fitted, drop=95)
        for change in (heavy, lower):
            self.assertGreater(change["SPRING_RATE"]["street"], base["SPRING_RATE"]["street"])
            self.assertGreater(change["DAMP_BUMP"]["street"], base["DAMP_BUMP"]["street"])
        self.assertLessEqual(lower["PACKER_RANGE"]["street"], 65)
        raised = garagetuning.tuning(stock, fitted, drop=-80)
        self.assertLessEqual(raised["SPRING_RATE"]["race"], 500*9.81/2/60)

    def test_central_spring_carries_both_wheels(self):
        wheel = axle()
        centre = dict(wheel, central=True, rate=100, dampers={"DAMP_BUMP":row(6400)})
        parallel = dict(wheel, heave={"SPRING_RATE":row(100), "DAMP_BUMP":row(6400)})
        left = garagetuning.tuning(wheel, wheel)
        only = garagetuning.tuning(centre, centre)
        both = garagetuning.tuning(parallel, parallel)
        for mode in ("street","sport","race"):
            for field in ("SPRING_RATE","DAMP_BUMP"):
                self.assertAlmostEqual(only[field][mode], 2*left[field][mode])
                self.assertAlmostEqual(both["HEAVE_"+field][mode], 2*both[field][mode])

    def test_short_extension_preserves_profile_choice_and_rebound_margin(self):
        stock = dict(axle(), rebound=65)
        spring = garagetuning.tuning(stock, stock)["SPRING_RATE"]
        self.assertLess(spring["street"], spring["sport"])
        self.assertLess(spring["sport"], spring["race"])
        self.assertGreater(stock["mass"]*9.81/2/spring["race"], stock["rebound"])
        self.assertLess(stock["mass"]*9.81/2/spring["street"], stock["compression"])

    def test_zero_parallel_spring_keeps_its_damper_and_manual_range(self):
        stock = dict(axle(), heave={"SPRING_RATE":row(0), "DAMP_BUMP":row(500)})
        settings = garagetuning.tuning(stock, stock)
        self.assertEqual(settings["HEAVE_SPRING_RATE"]["street"], 0)
        self.assertGreater(settings["HEAVE_SPRING_RATE"]["max"], 0)
        self.assertGreater(settings["HEAVE_DAMP_BUMP"]["max"], 500)

    def test_unknown_or_exhausted_stroke_and_disabled_components(self):
        stock = axle()
        stock["travel"] = {"BUMP_STOP_RATE":row(0)}
        stock["dampers"]["DAMP_FAST_BUMP"] = row(0)
        for stop in (0, 30, None):
            if stop is None:
                del stock["compression"]
            else:
                stock["compression"] = stop
            for values in garagetuning.tuning(stock, stock, drop=30).values():
                self.assertTrue(all(math.isfinite(v) for v in values.values()))
                self.assertGreater(values["max"], values["min"])

    def test_consuming_last_millimetre_of_travel_does_not_soften_springs(self):
        stock = dict(axle(), compression=80)
        last = garagetuning.tuning(stock, stock, drop=79)["SPRING_RATE"]
        end = garagetuning.tuning(stock, stock, drop=80)["SPRING_RATE"]
        for mode in ("street","sport","race"):
            self.assertGreaterEqual(end[mode], last[mode])


if __name__ == "__main__":
    unittest.main()
