"""Garage transmission swaps, tuning and export isolation."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30, transmission_cars
from app import garage as g, garagephysics as p


class TransmissionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        transmission_cars(self.root)
        self.request = dict(model=self.root.name,skin="red",front="stock",rear="stock",final="stock",
                            transmission=dict(source="car_b"),exportMode="physics")

    def test_gearing_inputs_remain_with_their_own_car_engine_and_gearbox(self):
        with (self.root/"data/drivetrain.ini").open("a") as out:
            out.write("[AUTOCLUTCH]\nMIN_RPM=1200\nMAX_RPM=1800\n")
        with (self.root/"data/tyres.ini").open("a") as out:
            out.write("DX_REF=1.2\n[FRONT_1]\nDX_REF=1.4\n[REAR_1]\nDX_REF=1.5\n")
        sets,_ = g.serve(self.ac,"/api/garage/engines/sets")
        stock = sets[self.root.name]["gearbox"]
        self.assertEqual(stock["mass"],1275)
        self.assertEqual(stock["frontShare"],.5)
        self.assertEqual(stock["launch"],[1200,1800])
        self.assertEqual(stock["motorInertia"],.15)
        self.assertEqual(stock["grip"],[None,[1.4,1.5]])
        donor = sets["car_b"]["gearbox"]
        self.assertNotIn("mass",donor)
        self.assertNotIn("launch",donor)
        self.assertEqual(donor["ratios"],[3.5,2,1.2])

    def test_clutch_source_is_independent_and_survives_reopen(self):
        stock = g.read_data(self.root)
        edit = dict(source=self.root.name,clutchSource="car_b")
        req = self.request | dict(transmission=edit)
        out = g.install(self.ac,req)
        data = g.read_data(self.root.parent/out["id"])
        draft,_ = g.serve(self.ac,"/api/garage/"+out["id"]+"/draft")
        self.assertEqual(draft["transmission"],edit)
        drive = p.ini(data,"drivetrain")
        self.assertEqual(drive.getint("CLUTCH","MAX_TORQUE"),400)
        self.assertEqual(drive.getint("GEARS","COUNT"),2)
        self.assertEqual(drive["TRACTION"]["TYPE"],"RWD")
        self.assertEqual(data["power.lut"],stock["power.lut"])
        self.assertEqual(data["setup.ini"],stock["setup.ini"])
        req["transmission"] = edit | dict(clutch=425)
        override = g._selection(self.ac,req)[2]
        self.assertEqual(p.ini(override,"drivetrain").getint("CLUTCH","MAX_TORQUE"),425)
        visual = g.install(self.ac,req | dict(exportMode="visual"))
        self.assertEqual(g.read_data(self.root.parent/visual["id"]),stock)
        for source in (None,"","../car_b"):
            with self.assertRaises(ValueError):
                g._selection(self.ac,req | dict(transmission=edit | dict(clutchSource=source)))

    def test_drive_only_changes_driven_wheels_and_diff(self):
        req = self.request | dict(transmission=dict(source=self.root.name,driveSource="car_b",diff=dict(POWER=.65)))
        before = g.preview(self.ac,self.request | dict(transmission=dict(source=self.root.name)))
        self.assertAlmostEqual(g.preview(self.ac,req)["speeds"][0],before["speeds"][0]*.28/.30445)
        data = g.read_data(self.root.parent/g.install(self.ac,req)["id"])
        drive = p.ini(data,"drivetrain")
        self.assertEqual(drive["TRACTION"]["TYPE"],"FWD")
        self.assertEqual(drive.getint("GEARS","COUNT"),2)
        self.assertAlmostEqual(drive.getfloat("DIFFERENTIAL","POWER"),.65)
        self.assertNotIn("DIFF_POWER",p.ini(data,"setup"))
        self.assertIn("GEAR_1",p.ini(data,"setup"))

    def test_drive_awd_copies_controller_and_isolates_tables(self):
        donor = self.root.parent/"car_b/data"
        path = donor/"drivetrain.ini"
        path.write_text(path.read_text().replace("TYPE=FWD","TYPE=AWD2")+
            "[AWD2]\nCENTRE_RAMP_TORQUE=80\nCENTRE_MAX_TORQUE=800\n"+
            "".join(f"{axle}_DIFF_{key}=0.3\n" for axle in ("FRONT","REAR") for key in ("POWER","COAST","PRELOAD")))
        (donor/"ctrl_awd2.ini").write_text("[CONTROLLER_0]\nLUT=shift.lut\n")
        # Donor and recipient tables can have different line endings. Preserve both byte for byte.
        donor_table, original_table = b"1|100\r\n", b"1|10\n"
        (donor/"shift.lut").write_bytes(donor_table)
        (self.root/"data/shift.lut").write_bytes(original_table)
        (self.root/"data/ctrl_single_lock.ini").write_text("[CONTROLLER_0]\nLUT=shift.lut\n")
        req = self.request | dict(transmission=dict(source="car_b",driveSource="car_b",diff=dict(REAR_DIFF_POWER=.6)))
        data = g.read_data(self.root.parent/g.install(self.ac,req)["id"])
        drive = p.ini(data,"drivetrain")
        self.assertEqual(drive["TRACTION"]["TYPE"],"AWD2")
        self.assertEqual(drive.getfloat("AWD2","REAR_DIFF_POWER"),.6)
        self.assertEqual(data["shift.lut"],original_table)
        self.assertEqual(data[p.ini(data,"ctrl_awd2")["CONTROLLER_0"]["LUT"]],donor_table)
        self.assertNotIn("ctrl_single_lock.ini",data)
        (donor/"shift.lut").unlink()
        with self.assertRaises(ValueError):
            g.install(self.ac,req)

    def test_catalogue_and_gearbox_only_swap(self):
        self.assertTrue(g.appearance(self.ac,self.root.name,"red")["transmission"])
        sets,_ = g.serve(self.ac,"/api/garage/engines/sets")
        self.assertEqual(sets["car_b"]["gearbox"]["ratios"], [3.5,2,1.2])
        self.assertEqual(len(g.preview(self.ac,self.request)["speeds"]),3)
        stock = g.read_data(self.root)
        car = g.install(self.ac,self.request)
        data = g.read_data(self.root.parent/car["id"])
        drive = p.ini(data,"drivetrain")
        self.assertEqual(drive["TRACTION"]["TYPE"],"RWD")
        self.assertEqual(drive.getint("CLUTCH","MAX_TORQUE"),180)
        self.assertEqual(drive.getint("GEARBOX","CHANGE_UP_TIME"),100)
        self.assertEqual(drive.getint("AUTO_SHIFTER","UP"),round(5500*7250/6000))
        self.assertEqual(data["engine.ini"],stock["engine.ini"])
        self.assertEqual(p.ini(data,"setup").sections(),["ENGINE_LIMITER","CAMBER_LF","DIFF_POWER"])
        draft,_ = g.serve(self.ac,"/api/garage/"+car["id"]+"/draft")
        self.assertEqual(draft["transmission"],self.request["transmission"])
        visual = g.install(self.ac,self.request | dict(exportMode="visual"))
        self.assertEqual(g.read_data(self.root.parent/visual["id"]),stock)
        self.assertEqual(g.read_data(self.root),stock)

    def test_motor_and_gearbox_share_one_limiter_and_independent_clutch(self):
        edit = dict(source="car_b",final=3.9,ratios=[3,2,1],upMs=90,blip=.65,diff=dict(POWER=.6))
        req = self.request | dict(engine=dict(source="car_b",clutch=True,limiter=5800),transmission=edit)
        out = g.install(self.ac,req)
        data = g.read_data(self.root.parent/out["id"])
        t = p.ini(data,"drivetrain")
        self.assertEqual(t.getint("AUTO_SHIFTER","UP"),round(5500*5800/6000))
        self.assertEqual(t.getint("CLUTCH","MAX_TORQUE"),400)
        self.assertEqual(t.getfloat("GEARS","FINAL"),3.9)
        self.assertEqual(t.getfloat("GEARS","GEAR_3"),1)
        self.assertEqual(t.getfloat("DIFFERENTIAL","POWER"),.6)
        self.assertEqual(t.getint("GEARBOX","CHANGE_UP_TIME"),90)
        self.assertEqual(t.getfloat("AUTOBLIP","LEVEL"),.65)
        self.assertEqual(p.ini(data,"setup").sections(),["CAMBER_LF"])

    def test_setup_and_awd_edits_are_scoped(self):
        path = self.root/"data/drivetrain.ini"
        path.write_text(path.read_text().replace("TYPE=RWD","TYPE=AWD2")+
                        "[AWD2]\nFRONT_DIFF_POWER=0.3\nCENTRE_MAX_TORQUE=750\n")
        edit = dict(source=self.root.name,diff=dict(FRONT_DIFF_POWER=.55),clutch=350,upRpm=6900)
        data = g._selection(self.ac,self.request | dict(transmission=edit))[2]
        t = p.ini(data,"drivetrain")
        self.assertEqual(t.getfloat("AWD2","FRONT_DIFF_POWER"),.55)
        self.assertEqual(t.getint("CLUTCH","MAX_TORQUE"),350)
        self.assertEqual(t.getint("AUTO_SHIFTER","UP"),6900)
        self.assertIn("GEAR_1",p.ini(data,"setup"))

    def test_rejects_bad_donor_or_overrides(self):
        for change in (dict(source="../"),dict(ratios=[3,2]),dict(ratios=[3,1,2]),dict(final=0),
                       dict(clutch=True),dict(diff=dict(FRONT_SHARE=50)),dict(upRpm=9000),dict(blip=2),
                       dict(downRpm=7100),dict(extra=1),dict(diff=dict(POWER=1.1))):
            with self.subTest(change), self.assertRaises((ValueError,FileNotFoundError)):
                g.install(self.ac,self.request | dict(transmission={"source":"car_b"} | change))
