"""Spring choices come from local AC data and are adapted again on export."""
from pathlib import Path
import json
import math
import sys
import tempfile
import unittest
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30, rim_car
from app import garage, garagephysics, garagerates


class SpringTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        self.donor = self.root.parent/"donor"
        (self.donor/"data").mkdir(parents=True)
        for car, mass, fraction in [(self.root,1170,.5),(self.donor,670,.4)]:
            # 2 struts with 80% of 50 kg each and a 90 kg solid axle.
            path = car/"data"
            (path/"car.ini").write_text(f"[BASIC]\nTOTALMASS={mass}\n")
            (path/"suspensions.ini").write_text(f"[BASIC]\nCG_LOCATION={fraction}\nWHEELBASE=2.5\n"
                "[FRONT]\nTYPE=STRUT\nHUB_MASS=50\nSPRING_RATE=21000\nPROGRESSIVE_SPRING_RATE=1200\nROD_LENGTH=.1\n"
                "[REAR]\nTYPE=AXLE\nHUB_MASS=90\nSPRING_RATE=30000\nPROGRESSIVE_SPRING_RATE=0\n")
            (path/"setup.ini").write_text("".join(f"[SPRING_RATE_{side}F]\nMIN=15\nMAX=30\nSTEP=5\n" for side in "LR")
                + "[DAMP_BUMP_LF]\nMIN=1\nMAX=4\nSTEP=1\n")
        self.request = dict(model=self.root.name,skin="red",front="stock",rear="stock",final="stock",
                            springs={"F":dict(source="donor", step=2)},exportMode="physics")

    def add_dampers(self):
        for car, rate, speed, bar in [(self.root,1000,.02,18000),(self.donor,2000,.04,0)]:
            path = car/"data/suspensions.ini"
            fields = (f"DAMP_BUMP={rate}\nDAMP_REBOUND=3200\nDAMP_FAST_BUMP=500\nDAMP_FAST_REBOUND=800\n"
                      f"DAMP_FAST_BUMPTHRESHOLD={speed}\nDAMP_FAST_REBOUNDTHRESHOLD=.055\n")
            path.write_text(path.read_text().replace("HUB_MASS=",fields+"HUB_MASS=")+f"[ARB]\nFRONT={bar}\nREAR=7000\n")
            (car/"data/setup.ini").write_text("".join(
                f"[{key}_{side}F]\nMIN=1000\nMAX=3000\nSTEP=500\n" for key in ("DAMP_BUMP","DAMP_REBOUND") for side in "LR")
                + "".join(f"[SPRING_RATE_{side}F]\nMIN=15\nMAX=30\nSTEP=5\n" for side in "LR")
                + "[ARB_FRONT]\nMIN=0\nMAX=20000\nSTEP=5000\n[ARB_REAR]\nMIN=0\nMAX=15000\nSTEP=1000\n")

    def test_tuning_uses_selected_tyres_without_moving_manual_ranges(self):
        self.add_dampers()
        cfg = self.root/"data/suspensions.ini"
        cfg.write_text(cfg.read_text().replace("HUB_MASS=", "BASEY=-.16\nHUB_MASS="))
        for car in (self.root, self.donor):
            (car/"data/tyres.ini").write_text("[COMPOUND_DEFAULT]\nINDEX=0\n" + "".join(
                f"[{axle}{suffix}]\nNAME=Test\nWIDTH=.21\nRADIUS=.30\nRIM_RADIUS=.20\nRATE={rate}\nDAMP=300\n"
                for suffix,rate in [("",160000),("_1",330000)] for axle in ("FRONT","REAR")))
        def choices(compound):
            url = "/api/garage/bmw_m3_e30/rates?" + urlencode({"compound":json.dumps(compound)})
            return garage.serve(self.ac,url)[0]
        stock, local, imported = self.options(), choices(1), choices(dict(model="donor",index=1))
        for source in (self.root.name, "donor"):
            for axle in ("F", "R"):
                base, changed, donor = [sets[source][axle]["tuning"] for sets in (stock,local,imported)]
                self.assertNotEqual(base["DAMP_FAST_BUMP"]["sport"], changed["DAMP_FAST_BUMP"]["sport"])
                self.assertEqual(changed, donor)
                for name, row in base.items():
                    for bound in ("min","max"):
                        self.assertEqual(row[bound],changed[name][bound])
        with self.assertRaises(ValueError):
            choices(dict(model="../invalid",index=1))

    def test_normalised_tuning_matches_catalogue_on_fixed_and_mixed_hardware(self):
        self.add_dampers()
        self.add_travel()
        car = self.root.name
        sets = self.options()
        def value(source, axle, field, position):
            span = sets[source][axle]["tuning"][field]
            return span["min"] + position*(span["max"]-span["min"])
        spring = value(car,"R","SPRING_RATE",.4)
        donor = sets["donor"]["R"]
        request = self.request | dict(
            springs={"R":dict(source=car,tune={"SPRING_RATE":.4})},
            dampers={"R":dict(source="donor",tune={"DAMP_FAST_BUMP":.6})},
            bars={"R":dict(source=car,tune={"ARB":.25})},
            travel={"F":dict(source=car,steps={"PACKER_RANGE":2},tune={"BUMP_STOP_RATE":.7})},
            heave={"F":dict(source=car,tune={"SPRING_RATE":.3,"DAMP_BUMP":.65})})
        out = garage.install(self.ac,request)
        installed = self.root.parent/out["id"]
        cfg = garagephysics.ini(garage.read_data(installed),"suspensions")
        self.assertAlmostEqual(cfg.getfloat("FRONT","SPRING_RATE"),21000)
        self.assertAlmostEqual(cfg.getfloat("REAR","SPRING_RATE"),spring*1000)
        self.assertAlmostEqual(cfg.getfloat("REAR","DAMP_FAST_BUMP"),
                               value("donor","R","DAMP_FAST_BUMP",.6)*math.sqrt(spring/donor["rate"]))
        self.assertAlmostEqual(cfg.getfloat("ARB","REAR"),value(car,"R","ARB",.25)*1000)
        self.assertAlmostEqual(cfg.getfloat("FRONT","BUMP_STOP_RATE"),value(car,"F","BUMP_STOP_RATE",.7)*1000)
        self.assertAlmostEqual(cfg.getfloat("FRONT","PACKER_RANGE"),.045)
        self.assertAlmostEqual(cfg.getfloat("HEAVE_FRONT","SPRING_RATE"),value(car,"F","HEAVE_SPRING_RATE",.3)*1000)
        self.assertAlmostEqual(cfg.getfloat("HEAVE_FRONT","DAMP_BUMP"),value(car,"F","HEAVE_DAMP_BUMP",.65))
        for kind in garagerates.KINDS:
            self.assertEqual(garage._draft(installed)[kind],request[kind])
        visual = garage.install(self.ac,request | dict(exportMode="visual"))
        self.assertEqual(garage.read_data(self.root.parent/visual["id"]),garage.read_data(self.root))

    def test_tuning_rejects_bad_positions_and_conflicting_clicks(self):
        for pos in (-1, 1.1, True, None, "0.5", float("nan")):
            with self.assertRaises(ValueError):
                garage.install(self.ac,self.request | dict(springs={"R":dict(source="donor",tune={"SPRING_RATE":pos})}))
        for invalid in [dict(tune={}),dict(tune={"ARB":.2}),dict(step=0,tune={"SPRING_RATE":.2})]:
            with self.assertRaises(ValueError):
                garage.install(self.ac,self.request | dict(springs={"F":dict(source="donor",**invalid)}))

    def test_damper_steps_and_bars_transfer_independently(self):
        self.add_dampers()
        choices = self.options()["donor"]["F"]
        self.assertEqual(choices["dampers"]["DAMP_BUMP"]["steps"],[2500,3750,5000,6250,7500])
        self.assertEqual(choices["bars"]["steps"],[0,12.5,25,37.5,50])
        request = self.request | dict(dampers={"F":dict(source="donor",steps={"DAMP_BUMP":3})},
                                      bars={"F":dict(source="donor"),"R":dict(source="donor",step=3)})
        out = garage.install(self.ac,request)
        data = garage.read_data(self.root.parent/out["id"])
        cfg = garagephysics.ini(data,"suspensions")
        self.assertEqual(cfg.getfloat("FRONT","SPRING_RATE"),62500)
        self.assertAlmostEqual(cfg.getfloat("FRONT","DAMP_BUMP"),6250*math.sqrt(25/21))
        self.assertAlmostEqual(cfg.getfloat("FRONT","DAMP_FAST_REBOUND"),2000*math.sqrt(25/21))
        self.assertEqual(cfg.getfloat("FRONT","DAMP_FAST_BUMPTHRESHOLD"),.04)
        self.assertEqual(cfg.getfloat("REAR","DAMP_BUMP"),1000)
        self.assertEqual(cfg.getfloat("ARB","FRONT"),0)
        self.assertEqual(cfg.getfloat("ARB","REAR"),5000)
        self.assertEqual(garagephysics.ini(data,"setup").sections(),[])
        out = garage.install(self.ac,request | dict(exportMode="visual"))
        self.assertEqual(garage.read_data(self.root.parent/out["id"]),garage.read_data(self.root))

    def test_short_travel_light_car_keeps_support_and_matches_damping(self):
        # Same front axle inputs as the 595 SS receiving the M3 E30 kit.
        self.add_dampers()
        for folder,mass,spring,rod,up,packer,stop,bump in [
            (self.root,385.2,13000,.040,.075,.100,30000,1000),
            (self.donor,1281,18000,.150,.080,.190,70000,2500)]:
            path = folder/"data/suspensions.ini"
            text = path.read_text().replace("CG_LOCATION=0.4","CG_LOCATION=0.5")
            text = text.replace("SPRING_RATE=21000",f"SPRING_RATE={spring}").replace("DAMP_BUMP=2000",f"DAMP_BUMP={bump}")
            path.write_text(text.replace("ROD_LENGTH=.1",f"ROD_LENGTH={rod}\nBUMPSTOP_UP={up}\nPACKER_RANGE={packer}\nBUMP_STOP_RATE={stop}"))
            (folder/"data/car.ini").write_text(f"[BASIC]\nTOTALMASS={mass}\n")
            (folder/"data/setup.ini").write_text("")
        front = self.options()["donor"]["F"]
        # A fixed spring can soften while the dry double-load case still
        # fits inside the first 100 mm, before the stock packer engages.
        rate = front["rate"]
        self.assertLess(rate,13)
        self.assertLess(107.6*9.81/rate,100)
        low = garage.serve(self.ac,"/api/garage/bmw_m3_e30/rates?frontDrop=30")[0]["donor"]["F"]
        self.assertGreater(low["rate"],rate)
        self.assertLess(107.6*9.81/low["rate"],85)
        lower = garage.serve(self.ac,"/api/garage/bmw_m3_e30/rates?frontDrop=40")[0]["donor"]["F"]
        self.assertAlmostEqual(lower["rate"],13)
        self.assertAlmostEqual(front["travel"]["PACKER_RANGE"]["rate"],100)
        self.assertGreaterEqual(front["travel"]["BUMP_STOP_RATE"]["rate"],30)
        expected = 2500*math.sqrt((107.6/555.5)*(rate/18))
        self.assertAlmostEqual(front["dampers"]["DAMP_BUMP"]["rate"],expected)
        choices = {k:{"F":{"source":"donor"}} for k in ("springs","travel","dampers")}
        out = garage.install(self.ac,self.request | choices)
        cfg = garagephysics.ini(garage.read_data(self.root.parent/out["id"]),"suspensions")
        self.assertAlmostEqual(cfg.getfloat("FRONT","SPRING_RATE"),rate*1000)
        self.assertAlmostEqual(cfg.getfloat("FRONT","DAMP_BUMP"),expected)
        self.assertAlmostEqual(cfg.getfloat("FRONT","PACKER_RANGE"),.100)
        self.assertEqual(cfg.getfloat("FRONT","ROD_LENGTH"),.040)
        self.assertEqual(cfg.getfloat("FRONT","BUMPSTOP_UP"),.075)
        self.assertEqual(cfg.getfloat("REAR","SPRING_RATE"),30000)

    def test_fixed_wheel_springs_preserve_softer_donor_order_with_travel_in_reserve(self):
        target,source = [garagerates.describe(garage.read_data(p))["R"] for p in (self.root,self.donor)]
        source.update(rate=6,mass=500)
        self.assertEqual(garagerates.adapt(target,source)["rate"],30)  # No stroke data
        target.update(compression=200,travel={"PACKER_RANGE":dict(rate=190,steps=[])})
        softer = garagerates.adapt(target,source)["rate"]
        firmer = garagerates.adapt(target,dict(source,rate=18))["rate"]
        self.assertLess(softer,firmer)
        self.assertLess(firmer,30)
        self.assertGreater(softer,500*9.81/190)
        self.assertEqual(garagerates.adapt(target,target)["rate"],30)
        self.assertEqual(garagerates.adapt(dict(target,central=True),source)["rate"],30)

    def test_damper_only_follows_recipient_springs(self):
        self.add_dampers()
        request = dict(self.request,dampers={"F":dict(source="donor")})
        del request["springs"]
        out = garage.install(self.ac,request)
        data = garage.read_data(self.root.parent/out["id"])
        cfg = garagephysics.ini(data,"suspensions")
        self.assertAlmostEqual(cfg.getfloat("FRONT","DAMP_BUMP"),2000*math.sqrt(2.5))
        self.assertEqual(cfg.getfloat("FRONT","SPRING_RATE"),21000)

    def test_softest_native_click_and_packer_limit_constrain_every_donor_click(self):
        self.add_travel()
        target,source = [garagerates.describe(garage.read_data(p))["F"] for p in (self.root,self.donor)]
        source["mass"] = 2000
        source["travel"]["PACKER_RANGE"].update(rate=180,steps=[160,180,200])
        fitted = garagerates.adapt(target,source)
        self.assertEqual(min(fitted["steps"]),15)
        self.assertGreater(fitted["rate"],15)
        self.assertAlmostEqual(max(fitted["travel"]["PACKER_RANGE"]["steps"]),55)
        self.assertEqual(garagerates.adapt(target,target)["steps"],target["steps"])

    def test_extreme_donor_keeps_distinct_clicks_below_stock_rate_on_stops(self):
        self.add_travel()
        target,source = [garagerates.describe(garage.read_data(p))["F"] for p in (self.root,self.donor)]
        source.update(rate=100,steps=[10,100,200])
        fitted = garagerates.adapt(target,source)
        self.assertAlmostEqual(fitted["steps"][0],15)
        self.assertAlmostEqual(fitted["steps"][-1],21+60)
        self.assertEqual(fitted["steps"][1],fitted["rate"])
        self.assertLess(fitted["steps"][0],fitted["rate"])
        self.assertGreater(fitted["steps"][2],fitted["rate"])

    def test_shorter_compression_stroke_limits_packer_before_export(self):
        self.add_travel()
        path = self.root/"data/suspensions.ini"
        path.write_text(path.read_text().replace("ROD_LENGTH=.1","ROD_LENGTH=-.03"))
        path.write_text(path.read_text().replace("BUMPSTOP_UP=.07","BUMPSTOP_UP=.07\nBUMPSTOP_DN=.08"))
        self.assertAlmostEqual(self.options()[self.root.name]["F"]["rebound"],-110)
        front = self.options()["donor"]["F"]
        self.assertAlmostEqual(max(front["travel"]["PACKER_RANGE"]["steps"]),40)
        for drop,end in [(10,30),(-20,40)]:
            row = garage.serve(self.ac,f"/api/garage/bmw_m3_e30/rates?frontDrop={drop}")[0]["donor"]["F"]
            self.assertAlmostEqual(max(row["travel"]["PACKER_RANGE"]["steps"]),end)
        out = garage.install(self.ac,self.request | dict(travel={"F":dict(source="donor",steps={"PACKER_RANGE":4})}))
        cfg = garagephysics.ini(garage.read_data(self.root.parent/out["id"]),"suspensions")
        self.assertAlmostEqual(cfg.getfloat("FRONT","PACKER_RANGE"),.04)
        rim_car(self.root)
        low = self.request | dict(travel={"F":dict(source="donor",steps={"PACKER_RANGE":4})},
                                  stance={"F":dict(height=-10,camber=0,toe=0)})
        out = garage.install(self.ac,low)
        cfg = garagephysics.ini(garage.read_data(self.root.parent/out["id"]),"suspensions")
        self.assertAlmostEqual(cfg.getfloat("FRONT","PACKER_RANGE"),.03)
        self.assertAlmostEqual(cfg.getfloat("FRONT","ROD_LENGTH"),-.04)

    def test_only_edited_original_damper_setting_is_pinned(self):
        self.add_dampers()
        request = self.request | dict(dampers={"F":dict(source=self.root.name,steps={"DAMP_BUMP":2})})
        del request["springs"]
        out = garage.install(self.ac,request)
        data = garage.read_data(self.root.parent/out["id"])
        self.assertEqual(garagephysics.ini(data,"suspensions").getfloat("FRONT","DAMP_BUMP"),2000)
        self.assertEqual(garagephysics.ini(data,"setup").sections(),
                         ["DAMP_REBOUND_LF","DAMP_REBOUND_RF","SPRING_RATE_LF","SPRING_RATE_RF","ARB_FRONT","ARB_REAR"])

    def test_reject_arbitrary_rates_or_steps(self):
        self.add_dampers()
        for kind,bad in [("bars",dict(source="donor",step=True)),("bars",dict(source="donor",step=5)),
                         ("dampers",dict(source="donor",steps={"DAMP_BUMP":-1})),
                         ("dampers",dict(source="donor",steps={"SPRING_RATE":2})),
                         ("dampers",dict(source="donor",steps={"DAMP_FAST_BUMP":0})),
                         ("dampers",dict(source="donor",rate=123)),("bars",dict(source="../donor"))]:
            with self.assertRaises(ValueError):
                garage.install(self.ac,self.request | {kind:{"F":bad}})

    def add_travel(self):
        for car in [self.root,self.donor]:
            path = car/"data/suspensions.ini"
            base = path.read_text().replace("HUB_MASS=", "PACKER_RANGE=.045\nBUMP_STOP_RATE=60000\nBUMPSTOP_UP=.07\nHUB_MASS=")
            path.write_text(base+"[HEAVE_FRONT]\nSPRING_RATE=80000\nPROGRESSIVE_SPRING_RATE=10000\n"
                "DAMP_BUMP=1100\nDAMP_REBOUND=900\nDAMP_FAST_BUMP=550\nDAMP_FAST_REBOUND=300\n"
                "DAMP_FAST_BUMPTHRESHOLD=.04\nDAMP_FAST_REBOUNDTHRESHOLD=.05\n")
            with (car/"data/setup.ini").open("a") as setup:
                for side in "LR":
                    setup.write(f"[PACKER_RANGE_{side}F]\nMIN=35\nMAX=55\nSTEP=5\n")
                    setup.write(f"[BUMP_STOP_RATE_{side}F]\nMIN=50\nMAX=80\nSTEP=10\n")
                setup.write("[SPRING_RATE_HF]\nMIN=60\nMAX=100\nSTEP=10\n")

    def test_ambiguous_packer_does_not_hide_the_other_parts(self):
        self.add_travel()
        path = self.donor/"data/suspensions.ini"
        path.write_text(path.read_text().replace("PACKER_RANGE=.045","PACKER_RANGE=.045 - .05"))
        self.assertEqual(list(self.options()["donor"]["F"]["travel"]),["BUMP_STOP_RATE"])

    def test_travel_uses_mm_and_adapted_bump_rates_without_moving_limits(self):
        self.add_travel()
        front = self.options()["donor"]["F"]
        self.assertEqual(front["travel"]["PACKER_RANGE"]["steps"],[35,40,45,50,55])
        self.assertEqual(front["travel"]["BUMP_STOP_RATE"]["steps"],[125,150,175,200])
        request = self.request | dict(travel={"F":dict(source="donor",steps={"PACKER_RANGE":3,"BUMP_STOP_RATE":2})},
                                      heave={"F":dict(source="donor",steps={"SPRING_RATE":3})})
        out = garage.install(self.ac,request)
        data = garage.read_data(self.root.parent/out["id"])
        cfg = garagephysics.ini(data,"suspensions")
        self.assertAlmostEqual(cfg.getfloat("FRONT","PACKER_RANGE"),.05)
        self.assertEqual(cfg.getfloat("FRONT","BUMP_STOP_RATE"),175000)
        self.assertEqual(cfg.getfloat("FRONT","BUMPSTOP_UP"),.07)
        self.assertEqual(cfg.getfloat("HEAVE_FRONT","SPRING_RATE"),225000)
        self.assertAlmostEqual(cfg.getfloat("HEAVE_FRONT","DAMP_BUMP"),2750*math.sqrt(90/80))
        self.assertEqual(cfg.getfloat("HEAVE_FRONT","PROGRESSIVE_SPRING_RATE"),25000)
        self.assertEqual(cfg.getfloat("FRONT","SPRING_RATE"),62500)
        self.assertEqual(garagephysics.ini(data,"setup").sections(),["DAMP_BUMP_LF"])

    def test_heave_requires_parallel_hardware_and_limits_come_from_setup(self):
        self.add_travel()
        for kind,bad in [("heave",{"R":dict(source="donor")}),
                         ("travel",{"F":dict(source="donor",steps={"BUMPSTOP_UP":0})}),
                         ("travel",{"F":dict(source="donor",steps={"PACKER_RANGE":5})})]:
            with self.assertRaises(ValueError):
                garage.install(self.ac,self.request | {kind:bad})

    def options(self):
        return garage.serve(self.ac,"/api/garage/bmw_m3_e30/rates")[0]

    def test_scaled_steps_keep_factory_rate_separate_and_rear_fixed(self):
        options = self.options()["donor"]
        self.assertAlmostEqual(options["F"]["rate"],52.5)
        self.assertEqual(options["F"]["steps"],[37.5,50,62.5,75])
        self.assertAlmostEqual(options["R"]["rate"],50)
        self.assertEqual(options["R"]["steps"],[])

    def test_export_preserves_original_other_axle_and_unrelated_setup(self):
        stock = garage.read_data(self.root)
        def exported(**changes):
            out = garage.install(self.ac,self.request | changes)
            return garage.read_data(self.root.parent/out["id"])
        self.assertEqual(exported(exportMode="visual"),stock)
        d = exported()
        cfg = garagephysics.ini(d,"suspensions")
        self.assertEqual(cfg.getfloat("FRONT","SPRING_RATE"),62500)
        self.assertEqual(cfg.getfloat("FRONT","PROGRESSIVE_SPRING_RATE"),3000)
        self.assertEqual(cfg.getfloat("FRONT","ROD_LENGTH"),.1)
        self.assertEqual(cfg.getfloat("REAR","SPRING_RATE"),30000)
        self.assertEqual(garagephysics.ini(d,"setup").sections(),["DAMP_BUMP_LF"])
        self.assertEqual(garage.read_data(self.root),stock)

    def test_central_only_and_optional_progression(self):
        path = self.root/"data/suspensions.ini"
        path.write_text(path.read_text().replace("SPRING_RATE=21000","SPRING_RATE=0")+
                        "[HEAVE_FRONT]\nSPRING_RATE=80000\nPROGRESSIVE_SPRING_RATE=\n")
        self.assertTrue(self.options()[self.root.name]["F"]["central"])
        out = garage.install(self.ac,self.request)
        cfg = garagephysics.ini(garage.read_data(self.root.parent/out["id"]),"suspensions")
        self.assertEqual(cfg.getfloat("FRONT","SPRING_RATE"),0)
        # The central spring carries the whole axle. Keep even the softest
        # donor setting (15 N/mm) at this car's native 80 N/mm minimum.
        self.assertAlmostEqual(cfg.getfloat("HEAVE_FRONT","SPRING_RATE"),80000*25/15)
        self.assertEqual(cfg.getfloat("HEAVE_FRONT","PROGRESSIVE_SPRING_RATE"),6400)

    def test_invalid_steps_and_sources(self):
        for bad in [{"R":dict(source="donor",step=0)}, {"F":dict(source="donor",step=4)},
                    {"F":dict(source="donor",step=True)},{"F":dict(source="donor",rate=123)},
                    {"F":dict(source="../donor")},{"X":dict(source="donor")},{}]:
            with self.assertRaises(ValueError):
                garage.install(self.ac,self.request | dict(springs=bad))


if __name__ == "__main__":
    unittest.main()
