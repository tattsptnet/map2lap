"""A coat follows the selected showroom triangles into a separate AC car."""
from io import BytesIO
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30
from app import garage
from track import kn5

BLUE = dict(color="#185AD9", finish="metallic", gloss=80, metal=65, flakes=35, clear=70)
RED = dict(color="#C12436", finish="matte", gloss=8, metal=0, flakes=0, clear=0)


def paint_request(ac, car, *layers):
    """Use the same geometry URL and region indices as the browser."""
    url = garage.appearance(ac, car, "red")["geometry"]
    paint = dict(geometry=url, layers=[dict(coat=coat, ids=ids) for coat, ids in layers])
    return dict(model=car, skin="red", front="stock", rear="stock", final="stock", paint=paint)


def panels(root):
    """Two disconnected doors in one paint mesh, with an independent pane of glass."""
    props = [(k, v, (0, 0), (0, 0, 0), (0, 0, 0, 0))
             for k, v in (("useDetail", 1), ("ksSpecular", 1), ("ksSpecularEXP", 50),
                          ("detailUVMultiplier", 20), ("fresnelMaxLevel", .5))]
    mats = [kn5.Material("shell", "ksPerPixelMultiMap_damage_dirt", 0, 0, 0, props,
                         [("txDiffuse", 0, "livery.dds"), ("txDetail", 3, "metal_detail.dds")]),
            kn5.Material("glass", "ksPerPixelReflection", 1, 0, 0, [], [])]
    for name in (root.name, root.name+"_LOD_B"):
        v = np.zeros(8, kn5.VERTEX)
        v["pos"] = [(x, y, z) for x in (-1, 1) for y in (0, 1) for z in (-1, 1)]
        v["normal"][:, 0] = 1
        faces = [0, 1, 2, 4, 5, 6, 2, 1, 3, 6, 5, 7]
        body = kn5.Node(2, "one", 1, visible=1, vertices=v, indices=faces, bs_center=(0, 0, 0))
        glass = kn5.Node(2, "window", 1, visible=1, vertices=v, indices=[0, 1, 4], material=1, bs_center=(0, 0, 0))
        scene = kn5.Node(1, "car", 1, matrix=np.eye(4).ravel(), children=[body, glass])
        kn5.write(root / (name+".kn5"), [("livery.dds", b"alpha and decals")], mats, scene)


class GaragePaintTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        panels(self.root)

    def test_body_decals_clip_to_the_selected_door_and_reopen_without_changing_stock(self):
        for name in (self.root.name, self.root.name+"_LOD_B"):
            self.assertEqual(len(kn5.walk_meshes(kn5.read(self.root/(name+".kn5"))["root"])), 2)
        request = paint_request(self.ac, self.root.name)
        design = dict(region=0, point=[1,.5,0], normal=[-1,0,0], right=[0,0,1],
                      size=400, angle=0, symbol="flag-at")
        request["paint"]["decals"] = [design]
        copy = self.root.parent/garage.install(self.ac,request)["id"]
        self.assertEqual(garage._draft(copy)["paint"]["decals"], [design])
        self.assertTrue((copy/"map2lap_decals.txt").exists())
        for path in copy.glob("*.kn5"):
            model = kn5.read(path)
            ink, = [m for m in kn5.walk_meshes(model["root"]) if m.name.startswith("M2L_Decal_")]
            self.assertEqual(model["materials"][ink.material].shader, "ksPerPixelAT")
            self.assertTrue(np.allclose(ink.vertices["pos"][:,0], -.9994, atol=.0001))
            self.assertAlmostEqual(float(np.ptp(ink.vertices["pos"][:,2])), .4, places=5)
            self.assertTrue(np.all((ink.vertices["uv"]>=0) & (ink.vertices["uv"]<=1)))
        request = paint_request(self.ac,self.root.name,(BLUE,[0]))
        request["paint"]["decals"] = [design,dict(design,angle=90,point=[1,.98,0],text="RACE",ink="#CC1122",letterSpacing=10)]
        other = self.root.parent/garage.install(self.ac,request)["id"]
        model = kn5.read(garage._main(other))
        ink = [m for m in kn5.walk_meshes(model["root"]) if m.name.startswith("M2L_Decal_")]
        self.assertEqual(len(ink), 2)
        self.assertLessEqual(ink[1].vertices["pos"][:,1].max(),1)
        self.assertEqual(len(kn5.walk_meshes(kn5.read(garage._main(self.root))["root"])), 2)

    def test_body_decal_spans_adjacent_panels_with_one_continuous_texture(self):
        for path in self.root.glob("*.kn5"):
            model = kn5.read(path)
            pieces = []
            for name,lo,hi in (("DOOR_L",-.8,-.003),("FENDER_L",.003,.9),("WINDOW",-.5,.5)):
                v = np.zeros(4, kn5.VERTEX)
                v["pos"] = [(-1,y,-z) for y in (0,1) for z in (lo,hi)]
                v["normal"][:,0] = 1
                pieces.append(kn5.Node(2,name,1,visible=1,material=int(name=="WINDOW"),vertices=v,
                                       indices=[0,2,1,2,3,1],bs_center=(0,0,0)))
            model["root"].children = pieces
            kn5.write(path,[("livery.dds",b"livery")],model["materials"],model["root"])
        request = paint_request(self.ac,self.root.name,(BLUE,[0]))
        request["paint"]["decals"] = [dict(symbol="none",text="RACING",ink="#FFFFFF",region=0,
                                          point=[1,.5,-.1],normal=[-1,0,0],right=[0,0,1],size=800,angle=0)]
        copy = self.root.parent/garage.install(self.ac,request)["id"]
        for path in copy.glob("*.kn5"):
            model = kn5.read(path)
            ink = [m for m in kn5.walk_meshes(model["root"]) if m.name.startswith("M2L_Decal_")]
            self.assertEqual(len(ink),2)
            self.assertEqual(ink[0].material,ink[1].material)
            for piece in ink:
                v = piece.vertices
                self.assertTrue(np.allclose(v["uv"][:,0],.5+(.1-v["pos"][:,2])/.8,atol=1e-5))
            self.assertAlmostEqual(float(np.ptp(np.concatenate([m.vertices["pos"][:,2] for m in ink]))),.8,places=5)

    def test_body_decal_lettering_matches_the_export_texture_and_preserves_physics(self):
        from app import garagebodydecals
        request = paint_request(self.ac, self.root.name)
        art = dict(symbol="none",text="RACE",ink="#4ACF81",letterHeight=125,letterSpacing=16)
        preview = Image.open(BytesIO(garagebodydecals.preview(art)))
        self.assertTrue(np.any(np.all(np.asarray(preview)==(74,207,129,255),axis=2)))
        request["paint"]["decals"] = [dict(art, region=0,point=[1,.5,0],normal=[-1,0,0],right=[0,0,1],size=600,angle=0)]
        copy = self.root.parent/garage.install(self.ac,request)["id"]
        self.assertEqual(garage.read_data(copy),garage.read_data(self.root))
        material = garage.appearance(self.ac,copy.name,"red")["materials"][-1]
        self.assertEqual(material["cutoff"],.5)
        self.assertNotIn("kit",material)
        model = kn5.read(garage._main(copy))
        self.assertTrue(np.array_equal(preview,Image.open(BytesIO(model["textures"][-1][2]))))
        for bad in (None, {}, dict(art, text="   "),dict(art,letterHeight=1000)):
            with self.assertRaises(ValueError):
                garagebodydecals.preview(bad)

    def test_invalid_body_decals_are_rejected_even_with_valid_paint(self):
        request = paint_request(self.ac,self.root.name,(BLUE,[0]))
        design = dict(region=0, point=[1,.5,0], normal=[-1,0,0], right=[0,0,1],
                      size=400, angle=0, symbol="flag-at")
        for patch in (dict(size=-1),dict(angle=500),dict(symbol="unknown"),dict(region=1),
                      dict(right=[0,0,0]),dict(point=[1,2]),dict(normal=[0,0,1]),dict(symbol="upload")):
            request["paint"]["decals"] = [dict(design,**patch)]
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                garage.install(self.ac,request)

    def test_roof_follows_the_fold_instead_of_cutting_diagonals(self):
        from app import garagepanels
        # The normal on the gutter is shared. Only one triangle of each
        # sloping quad qualifies by height, even though both are below the fold.
        verts = np.array([(x,y,z,0,1,0,0,0) for x,y in [(-.55,1),(.55,1),(.64,.77),(.7,.3)]
                          for z in (-.6,0,.6)])
        faces = np.array([face for a in (0,1,3,4,6,7) for face in ((a,a+1,a+3),(a+1,a+4,a+3))])
        seed = verts[faces,1].mean(axis=1) > .89
        self.assertEqual(seed.sum(),6)
        _, roof = garagepanels.divide(verts, faces, seed)
        np.testing.assert_array_equal(roof, np.arange(len(faces)) < 4)

    def test_welded_body_panels_have_separate_coats_after_existing_detail_ids(self):
        # The artist's seam between front and back disappears in the welded inspector.
        for path in self.root.glob("*.kn5"):
            model = kn5.read(path)
            body = model["root"].children[0]
            v = np.zeros(8, kn5.VERTEX)
            v["pos"] = [(x,.45,z) for a,b in ((-1,0),(0,1)) for z in (a,b) for x in (-.8,.8)]
            v["uv"] = [(x,y) for _ in range(2) for y in (0,1) for x in (0,1)]
            body.vertices = v
            body.indices = np.array([0,1,2, 4,5,6, 2,1,3, 6,5,7])
            kn5.write(path,[(k,b) for k,_,b in model["textures"]],model["materials"],model["root"])
        request = paint_request(self.ac,self.root.name,(BLUE,[2]))
        raw,_ = garage.serve(self.ac,request["paint"]["geometry"])
        size, = struct.unpack_from("<I",raw)
        body, glass = json.loads(raw[4:4+size])
        self.assertEqual(glass["detailStart"],1)
        self.assertEqual(len(body["pieces"]),1)
        self.assertEqual(len(body["paint"]),2)
        self.assertEqual(body["paint"][1][5],dict(id=2,parent=0))
        self.assertEqual([r[2] for r in body["paint"]],[[0,3,6,3],[3,3,9,3]])
        out = garage.install(self.ac,request)
        for path in (self.root.parent/out["id"]).glob("*.kn5"):
            stock, painted, glass = kn5.read(path)["root"].children
            self.assertEqual((stock.material,glass.material),(0,1))
            self.assertNotEqual(painted.material,0)
            self.assertEqual(len(painted.indices),6)
            self.assertEqual(painted.vertices["pos"][:,2].min(),0)
        draft,_ = garage.serve(self.ac,"/api/garage/"+out["id"]+"/draft")
        self.assertEqual(draft["paint"]["panelVersion"],1)

    def test_roof_does_not_leave_a_separate_paint_strip_on_the_window_lip(self):
        from app import garagepanels
        # The upper sheet ends at a UV seam. The rear window surround has
        # a two millimetre horizontal return before turning downwards.
        verts = np.array([(x,y,z,0,1,0,x,t) for y,z,t in
                          [(1,-1,0),(1,0,1),(1,0,0),(1,.002,.01),(.5,.2,1)] for x in (-.5,.5)])
        faces = np.array([[i,i+1,i+2] if j==0 else [i+2,i+1,i+3] for i in (0,4,6) for j in (0,1)])
        labels, roof = garagepanels.divide(verts,faces,np.arange(6)<4)
        self.assertEqual(len(np.unique(labels)),2)
        np.testing.assert_array_equal(roof,np.arange(6)<2)

    def test_split_vertex_buffer_alone_does_not_make_triangular_panels(self):
        from app import garagepanels
        verts = np.array([(x,1,z,0,1,0,x,z) for x,z in [(0,0),(1,0),(0,1),(0,1),(1,0),(1,1)]])
        panels, _ = garagepanels.divide(verts,np.arange(6).reshape(2,3),None)
        self.assertEqual(len(np.unique(panels)),1)

    def test_mirrored_uv_halves_are_one_panel(self):
        from app import garagepanels
        verts = np.array([(x,1,z,0,1,0,u,v) for a,b in ((-1,0),(0,1)) for v,z in enumerate((0,1))
                          for u,x in enumerate((a,b))])
        faces = np.array([[0,1,2],[2,1,3],[4,5,6],[6,5,7]])
        panels, _ = garagepanels.divide(verts,faces,None)
        self.assertEqual(len(np.unique(panels)),1)

    def test_opaque_skin_recolours_pigment_and_preserves_carbon_and_print(self):
        from app import garagecoats
        props = [(k, v, (0, 0), (0, 0, 0), (0, 0, 0, 0)) for k,v in (("useDetail",1),("detailUVMultiplier",12))]
        mat = kn5.Material("EXT_Skin", "ksPerPixelMultiMap_damage_dirt", 0, 0, 0, props,
                           [("txDiffuse",0,"skin.dds"),("txDetail",3,"Carbon.dds")])
        raw = BytesIO()
        skin = Image.new("RGBA", (16,16), (200,20,10,255))
        for x, pixel in enumerate([(255,255,255,255), (0,0,0,255), (200,20,10,12), (255,190,20,255)]):
            skin.putpixel((x,0),pixel)
        skin.save(raw,"DDS")
        painted, images = garagecoats.material(mat,0,BLUE,lambda _:raw.getvalue())
        self.assertEqual(painted.maps[1],mat.maps[1])
        self.assertEqual(painted.props[1],mat.props[1])
        with Image.open(BytesIO(images[0][1])) as image:
            self.assertEqual(image.getpixel((4,0)),(24,90,217,255))
            for x in range(4):
                self.assertEqual(image.getpixel((x,0)),skin.getpixel((x,0)))

    def test_carbon_floor_has_separate_ids_and_keeps_weave_on_both_levels(self):
        for path in self.root.glob("*.kn5"):
            model = kn5.read(path)
            props = [(k,v,(0,0),(0,0,0),(0,0,0,0)) for k,v in (("useDetail",1),("detailUVMultiplier",20))]
            floor = kn5.Material("EXT_FondoScocca", "ksPerPixelMultiMap_damage_dirt", 0,0,0, props,
                                 [("txDiffuse",0,"base.dds"),("txDetail",3,"Carbon.dds")])
            interior = kn5.Material("INT_Cockpit",floor.shader,0,0,0,props,floor.maps)
            tree = model["root"]
            for i in (2,3):
                v = np.zeros(3, kn5.VERTEX)
                v["pos"] = [(-.6,.1,0),(.6,.1,0),(.6,.1,.4)]
                tree.children.insert(0,kn5.Node(2, "POLYMSH"+str(i), 1, visible=1, vertices=v,
                                                 indices=[0,1,2], material=i, bs_center=(0,0,0)))
            textures = [(n,b) for n,_,b in model["textures"]]
            weave = Image.new("RGBA",(4,4),(40,40,40,200))
            weave.paste((12,12,12,7),(0,0,2,4))
            for filename,image in (("Carbon.dds",weave),("base.dds",Image.new("RGBA",(4,4),(200,200,200,1)))):
                data = BytesIO()
                image.save(data,"DDS")
                textures.append((filename,data.getvalue()))
            kn5.write(path,textures,model["materials"]+[floor,interior],tree)
        info = garage.appearance(self.ac,self.root.name,"red")
        raw, _ = garage.serve(self.ac, info["geometry"])
        size, = struct.unpack_from("<I",raw)
        cockpit,floor,body,_ = json.loads(raw[4:4+size])
        self.assertNotIn("paint",cockpit)
        self.assertEqual(floor.get("paint"),[[0,"carbon",[0,3]]])
        self.assertEqual((body["paintStart"],floor["paintStart"]),(0,2))
        self.assertEqual(info["materials"][2]["baseColor"],"#1A1A1A")
        out = garage.install(self.ac,paint_request(self.ac,self.root.name,(BLUE,[2])))
        for path in (self.root.parent/out["id"]).glob("*.kn5"):
            model = kn5.read(path)
            cabin,part,shell,_ = model["root"].children
            self.assertEqual((cabin.material,shell.material),(3,0))
            mat = model["materials"][part.material]
            self.assertEqual(mat.maps[0],("txDiffuse",0,"base.dds"))
            self.assertEqual(mat.props[1][1],20)
            raw = next(b for k,_,b in model["textures"] if k==mat.maps[1][2])
            with Image.open(BytesIO(raw)) as image:
                low,high = image.getpixel((0,0)),image.getpixel((3,0))
                self.assertEqual((low[3],high[3]),(7,200))
                self.assertLess(low[2],high[2])
                self.assertGreater(low[2],low[0])
                self.assertGreater(high[2],high[0])

    def test_solid_carbon_replaces_weave_and_disables_thread_normals_only(self):
        from app import garagecoats
        props = [(k,v,(0,0),(0,0,0),(0,0,0,0)) for k,v in
                 (("useDetail",1),("detailUVMultiplier",20),("detailNormalBlend",.5))]
        mat = kn5.Material("EXT_Carbon","ksPerPixelMultiMap_NMDetail",0,0,0,props,
                           [("txDiffuse",0,"base.dds"),("txNormal",1,"body_nm.dds"),
                            ("txDetail",3,"carbon.dds"),("txNormalDetail",4,"carbon_nm.dds")])
        coat = BLUE | dict(cover=True,flakes=50)
        painted, images = garagecoats.material(mat,0,coat,lambda _: self.fail("Solid paint needs no weave"))
        params = {k:v for k,v,*_ in painted.props}
        self.assertEqual(params["detailNormalBlend"],0)
        self.assertEqual(params["detailUVMultiplier"],46)
        maps = {k:f for k,_,f in painted.maps}
        self.assertEqual(maps["txNormal"],"body_nm.dds")
        self.assertIn(maps["txDetail"],dict(images))
        with Image.open(BytesIO(dict(images)[maps["txDiffuse"]])) as image:
            self.assertEqual(image.getpixel((0,0)),(255,255,255,0))
        self.assertEqual(garagecoats.read_coat(painted.name),coat)

    def test_carbon_diffuse_preserves_threads_unless_full_coverage_is_selected(self):
        from app import garagecoats
        mat = kn5.Material("EXT_Carbon", "ksPerPixelNM", 0, 0, 0, [],
                           [("txDiffuse", 0, "carbon_diff.dds"),("txNormal",1,"carbon_diff_NM.dds")])
        weave = Image.new("RGBA", (4,4), (32,32,32,200))
        weave.putpixel((0,0), (0,0,0,7))
        raw = BytesIO()
        weave.save(raw,"DDS")
        for coat, alpha in ((BLUE, 7), (BLUE | dict(cover=True), 255)):
            finish, images = garagecoats.material(mat,0,coat,lambda _:raw.getvalue())
            normal = dict((k,f) for k,_,f in finish.maps)["txNormal"]
            if coat.get("cover"):
                with Image.open(BytesIO(dict(images)[normal])) as flat:
                    self.assertEqual(flat.getpixel((0,0)),(128,128,255,255))
            else:
                self.assertEqual(normal,"carbon_diff_NM.dds")
            with Image.open(BytesIO(images[0][1])) as painted:
                self.assertEqual(painted.getpixel((0,0))[3], alpha)
                if alpha == 7:
                    self.assertEqual(painted.getpixel((0,0))[:3], (0,0,0))
                    self.assertGreater(painted.getpixel((1,1))[2], painted.getpixel((1,1))[0])

    def test_paint_keeps_alpha_tested_spring_windings(self):
        from app import garagecoats
        spring = kn5.Material("Spring", "ksPerPixelAT_NM", 0, 1, 0, [], [("txDiffuse", 0, "coil.dds")])
        raw = BytesIO()
        winding = Image.new("RGBA", (4, 4), "black")
        winding.putpixel((1, 0), (90, 90, 90, 255))
        winding.putpixel((0, 1), (255, 255, 255, 0))
        winding.save(raw, "DDS")
        painted, images = garagecoats.material(spring, 0, RED | dict(cover=True), lambda _: raw.getvalue())
        self.assertTrue(painted.alpha_tested)
        with Image.open(BytesIO(images[0][1])) as image:
            self.assertEqual(image.getpixel((0, 1))[3], 0)
            # Shading can represent the windings even on opaque areas of the atlas.
            self.assertEqual(image.getpixel((1, 0)), (193, 36, 54, 255))
            self.assertLess(image.getpixel((0, 0))[0], image.getpixel((1, 0))[0])
            self.assertGreaterEqual(image.getpixel((0, 0))[0], 193//2)

    def test_suspension_atlas_links_are_pickable_in_both_layouts_after_named_hardware(self):
        from garage_fixture import suspension_colour
        for path in self.root.glob("*.kn5"):
            model = kn5.read(path)
            materials = model["materials"]
            materials.append(kn5.Material("EXT_sospensioni", "ksPerPixel", 0, 0, 0, [], []))
            for i, x in enumerate((.1, -.25)):
                v = np.zeros(3, kn5.VERTEX)
                v["pos"] = [(x,.3,1), (x+.5,.3,1), (x+.5,.35,1)]
                model["root"].children.append(kn5.Node(2, f"POLYMSH{i}", 1, visible=1, vertices=v,
                    indices=[0,1,2], material=len(materials)-1, bs_center=(0,0,0)))
            kn5.write(path, [(k,v) for k,_,v in model["textures"]], materials, model["root"])
        suspension_colour(self.root)
        request = paint_request(self.ac, self.root.name)
        raw, _ = garage.serve(self.ac, request["paint"]["geometry"])
        size, = struct.unpack_from("<I",raw)
        batches = json.loads(raw[4:4+size])
        links = next(b for b in batches if b["material"] == 2)
        self.assertEqual(links.get("paint"), [[0, "suspension", [0,3], "Arms", "F"]])
        self.assertEqual(links["paintStart"], 5)
        self.assertEqual(links["pieces"][0][1], "suspension")
        request["paint"]["layers"] = [dict(coat=BLUE | dict(cover=True),ids=[5])]
        out = garage.install(self.ac, request | dict(exportMode="visual"))
        for path in (self.root.parent/out["id"]).glob("*.kn5"):
            model = kn5.read(path, bind_pose=True)
            painted = [m.name for m in kn5.walk_meshes(model["root"]) if model["materials"][m.material].name.startswith("M2LP_")]
            self.assertEqual(painted, ["POLYMSH0"])

    def test_suspension_colour_isolates_selected_rigid_mesh_on_shared_atlas(self):
        from garage_fixture import suspension_colour
        suspension_colour(self.root)
        request = paint_request(self.ac,self.root.name)
        raw,_ = garage.serve(self.ac,request["paint"]["geometry"])
        size, = struct.unpack_from("<I",raw)
        batches = json.loads(raw[4:4+size])
        zones = [(b["paintStart"]+i,row[3]) for b in batches for i,row in enumerate(b.get("paint",[]))
                 if row[1]=="suspension"]
        self.assertEqual([name for _,name in zones],["Springs","Springs","Dampers"])
        request["paint"]["layers"] = [dict(coat=BLUE | dict(cover=True),ids=[zones[0][0]])]
        out = garage.install(self.ac,request | dict(exportMode="visual"))
        for path in (self.root.parent/out["id"]).glob("*.kn5"):
            model = kn5.read(path,bind_pose=True)
            painted = [m.name for m in kn5.walk_meshes(model["root"]) if model["materials"][m.material].name.startswith("M2LP_")]
            self.assertEqual(painted,["GEO_SPRING_LF"])

    def test_solid_livery_is_detected_per_panel_and_only_for_the_embedded_mask(self):
        path = self.root / (self.root.name+".kn5")
        model = kn5.read(path)
        # Shared material, left panel covered in solid black, right takes the detail paint.
        shell = model["root"].children[0]
        shell.vertices = shell.vertices.copy()
        shell.vertices["uv"] = [(u, v) for u in (.1,.4,.6,.9) for v in (.2,.8)]
        mask = Image.new("RGBA", (32,32), (250,250,250,0))
        mask.paste((21,21,21,255), (0,0,16,32))
        def geometry():
            data = BytesIO()
            mask.save(data, "DDS")
            kn5.write(path, [("livery.dds", data.getvalue()), ("metal_detail.dds", data.getvalue())],
                      model["materials"], model["root"])
            info = garage.appearance(self.ac, self.root.name, "red")
            raw, _ = garage.serve(self.ac, info["geometry"])
            size, = struct.unpack_from("<I",raw)
            return json.loads(raw[4:4+size])[0], info["materials"][0]
        body, finish = geometry()
        self.assertEqual(body.get("solidPanels"), {"0":"#151515"})
        self.assertTrue(finish["embeddedMask"])
        mask.paste((255,255,255,255), (0,0,8,32))
        self.assertNotIn("solidPanels", geometry()[0])
        mask.save(self.root/"skins"/"red"/"livery.dds","DDS")
        self.assertFalse(geometry()[1].get("embeddedMask"))

    def test_grille_slats_share_plastic_with_cabin_but_take_independent_coats(self):
        for path in self.root.glob("*.kn5"):
            model = kn5.read(path)
            plastic = kn5.Material("CAR_black_plastic","ksPerPixelReflection",0,0,0,[],[("txDiffuse",0,"trim.dds")])
            vertices = np.zeros(12, kn5.VERTEX)
            vertices["pos"] = [(x+dx,y,1.1) for x in (-.38,-.16,.16,.38)
                               for dx,y in ((0,.45),(.02,.45),(0,.6))]
            for name in ("INTERNO_HI","GEO_FRONTBUMPER_SUB3"):
                model["root"].children.append(kn5.Node(2,name,1,visible=1,vertices=vertices,
                                                      indices=list(range(12)),material=2,bs_center=(0,0,0)))
            data = BytesIO()
            Image.new("RGBA",(4,4),(13,13,13,255)).save(data,"DDS")
            textures = [(k,b) for k,_,b in model["textures"]] + [("trim.dds",data.getvalue())]
            kn5.write(path,textures,model["materials"]+[plastic],model["root"])
        request = paint_request(self.ac,self.root.name,(BLUE | dict(cover=True),[3]))
        raw, _ = garage.serve(self.ac,request["paint"]["geometry"])
        size, = struct.unpack_from("<I",raw)
        grille = json.loads(raw[4:4+size])[-1]
        self.assertEqual(grille.get("paint"),[[i+4,"grille", [12+3*i,3]] for i in range(4)])
        self.assertEqual(grille["paintStart"], 2)
        self.assertEqual(grille.get("solidPanels"), {str(i):"#0D0D0D" for i in range(4)})
        self.assertTrue(garage.appearance(self.ac,self.root.name,"red")["materials"][2]["embeddedMask"])
        out = garage.install(self.ac,request)
        for path in (self.root.parent/out["id"]).glob("*.kn5"):
            model = kn5.read(path)
            painted = [m for m in kn5.walk_meshes(model["root"]) if m.material>=3]
            self.assertEqual(len(painted),1)
            self.assertIn("FRONTBUMPER",painted[0].name)
            self.assertEqual(len(painted[0].indices),3)

    def test_rear_mesh_keeps_its_holes_without_painting_the_front_grid_or_cabin(self):
        image = Image.new("RGBA",(4,4),(16,16,16,255))
        image.paste((0,0,0,0),(0,0,2,4))
        data = BytesIO()
        image.save(data,"DDS")
        for path in self.root.glob("*.kn5"):
            model = kn5.read(path)
            grid = kn5.Material("CAR_front_grid","ksPerPixelAT_NM",0,1,0,[],
                                [("txDiffuse",0,"grid.dds"),("txNormal",1,"grid_nm.dds")])
            for name,z in (("GEO_FRONTBUMPER_SUB1",1.1),("GEO_REARBUMPER_SUB3",-1.1),("COCKPIT_HR",0)):
                vertices = np.zeros(3, kn5.VERTEX)
                vertices["pos"] = [(-.3,.3,z),(.3,.3,z),(0,.5,z)]
                model["root"].children.append(kn5.Node(2,name,1,visible=1,vertices=vertices,
                                                      indices=[0,1,2],material=2,bs_center=(0,0,0)))
            textures = [(k,b) for k,_,b in model["textures"]] + [("grid.dds",data.getvalue())]
            kn5.write(path,textures,model["materials"]+[grid],model["root"])
        request = paint_request(self.ac,self.root.name,(BLUE | dict(cover=True),[4]))
        raw, _ = garage.serve(self.ac,request["paint"]["geometry"])
        size, = struct.unpack_from("<I",raw)
        grille = json.loads(raw[4:4+size])[-1]
        self.assertEqual(grille.get("details", [])[:2],[[0,"front_mesh",[0,3]],[1,"rear_mesh",[3,3]]])
        self.assertEqual(grille["detailStart"], 3)
        out = garage.install(self.ac,request)
        for path in (self.root.parent/out["id"]).glob("*.kn5"):
            model = kn5.read(path)
            front,rear,cabin = model["root"].children[-3:]
            self.assertEqual((front.material,cabin.material),(2,2))
            mat = model["materials"][rear.material]
            self.assertTrue(mat.alpha_tested)
            self.assertEqual(mat.maps[1],grid.maps[1])
            pixels = next(b for k,_,b in model["textures"] if k==mat.maps[0][2])
            with Image.open(BytesIO(pixels)) as painted:
                np.testing.assert_array_equal(np.asarray(painted)[:,:,3],np.asarray(image)[:,:,3])
                self.assertGreater(painted.getpixel((3,0))[2],100)

    def test_dark_leather_grain_keeps_the_selected_colour_and_its_own_mask(self):
        def dds(left,right):
            image = Image.new("RGBA",(4,4),left)
            image.paste(right,(2,0,4,4))
            buf = BytesIO()
            image.save(buf,"DDS")
            return buf.getvalue()

        # A dark detail map covers the whole handle when the AO alpha is zero.
        ao = dds((112,112,112,0),(160,160,160,255))
        leather = dds((37,35,34,45),(53,49,46,170))
        path = self.root/"bmw_m3_e30.kn5"
        model = kn5.read(path)
        mat = model["materials"][1]
        mat.name,mat.shader,mat.blend = "int_plastic_leatherish","ksPerPixelMultiMap_NMDetail",0
        mat.props = model["materials"][0].props
        mat.maps = [("txDiffuse",0,"ao.dds"),("txDetail",3,"grain.dds"),("txNormalDetail",4,"normal.dds")]
        textures = [(k,b) for k,_,b in model["textures"]]+[("ao.dds",ao),("grain.dds",leather)]
        kn5.write(path,textures,model["materials"],model["root"])
        info = garage.appearance(self.ac,self.root.name,"red")["materials"][1]
        preview = garage.serve(self.ac,info["detail"])[0]
        self.assertEqual(struct.unpack_from("<I",preview,28)[0],3)
        self.assertEqual(list(preview[-4:]),[40,42,45,108])
        self.assertEqual(garage.serve(self.ac,info["map"])[0],ao)
        out = garage.install(self.ac,paint_request(self.ac,self.root.name,(RED,[2])))
        changed = kn5.read(self.root.parent/out["id"]/path.name)
        finish = changed["materials"][changed["root"].children[-1].material]
        slots = {k:name for k,_,name in finish.maps}
        data = {k:b for k,_,b in changed["textures"]}
        self.assertNotEqual(slots["txDetail"],"grain.dds")
        self.assertEqual(data["grain.dds"],leather)
        self.assertEqual(slots["txNormalDetail"],"normal.dds")
        self.assertEqual(finish.props,changed["materials"][1].props)
        self.assertAlmostEqual(info["detailMid"],43/255,delta=.01)
        grain = np.asarray(Image.open(BytesIO(data[slots["txDetail"]])))
        base = np.asarray(Image.open(BytesIO(data[slots["txDiffuse"]])))
        self.assertEqual(list(grain[0,:,3]),[45,45,170,170])
        self.assertEqual(list(base[0,:,3]),[0,0,255,255])
        self.assertLess(grain[0,0,0],grain[0,3,0])
        self.assertEqual(grain[0,0,0],grain[0,0,2])
        self.assertGreater(float(base[0,0,0])*grain[0,0,0]/255, .75*193)

    def test_new_islands_follow_old_ids_keep_glass_and_find_springs_in_a_combined_mesh(self):
        for path in self.root.glob("*.kn5"):
            model = kn5.read(path)
            props = [("ksEmissive",1,(0,0),(1,2,3),(0,0,0,0))]
            model["materials"][1].props = props
            model["materials"][1].maps = [("txDiffuse",0,"shared.dds")]
            model["materials"].append(kn5.Material("CAR_suspensions","ksPerPixel",0,0,0,[],[("txDiffuse",0,"shared.dds")]))
            v = np.zeros(9,kn5.VERTEX)
            v["pos"] = [(x,y,z) for z in (-1,1) for x,y in ((.5,.3),(.55,.3),(.5,.65))] + [
                (.5,.31,1),(.66,.32,1),(.55,.34,1)]
            model["root"].children.append(kn5.Node(2,"POLYMSH_SUB8",1,visible=1,vertices=v,indices=list(range(9)),
                                                   material=2,bs_center=(0,0,0)))
            image = Image.new("RGBA",(4,4),(12,12,12,140))
            image.paste((175,175,175,42),(0,0,2,4))
            data = BytesIO()
            image.save(data,"DDS")
            textures = [(k,b) for k,_,b in model["textures"]] + [("shared.dds",data.getvalue())]
            kn5.write(path,textures,model["materials"],model["root"])
        request = paint_request(self.ac,self.root.name,(BLUE | dict(cover=True),[2,3]))
        raw,_ = garage.serve(self.ac,request["paint"]["geometry"])
        size, = struct.unpack_from("<I",raw)
        body,glass,coils = json.loads(raw[4:4+size])
        self.assertEqual(body["paintStart"],0)
        self.assertEqual(glass.get("detailStart"),2)
        self.assertEqual(coils["detailStart"],3)
        self.assertEqual([r[3:] for r in coils["details"]],[["Springs","R"],["Springs","F"],["Arms","F"]])
        out = garage.install(self.ac,request)
        for path in (self.root.parent/out["id"]).glob("*.kn5"):
            model = kn5.read(path)
            body,glass,stock,coil = model["root"].children
            self.assertEqual((body.material,stock.material,len(stock.indices)),(0,2,6))
            self.assertEqual(len(coil.indices),3)
            self.assertTrue(model["materials"][glass.material].blend)
            self.assertEqual(model["materials"][glass.material].props,model["materials"][1].props)
            for node in (glass,coil):
                slot = model["materials"][node.material].maps[0][2]
                raw = next(b for k,_,b in model["textures"] if k==slot)
                with Image.open(BytesIO(raw)) as im:
                    np.testing.assert_array_equal(np.asarray(im)[:,:,3],np.asarray(image)[:,:,3])
                    self.assertGreater(im.getpixel((0,0))[2],im.getpixel((3,0))[2])
                    self.assertGreater(im.getpixel((3,0))[2],im.getpixel((3,0))[0])

    def test_body_paint_excludes_glass_and_keeps_the_existing_piece_order(self):
        raw, _ = garage.serve(self.ac, garage.appearance(self.ac, self.root.name, "red")["geometry"])
        size, = struct.unpack_from("<I", raw)
        body, glass = json.loads(raw[4:4+size])
        self.assertEqual(body["paint"], [[0, "body", [0, 6]], [1, "body", [6, 6]]])
        self.assertFalse(glass.get("paint"))

    def test_rubber_appends_after_existing_regions_and_colours_both_rolling_maps(self):
        for path in self.root.glob("*.kn5"):
            model = kn5.read(path)
            tyre = kn5.Material("EXT_Wheel", "ksTyres", 0, 0, 0, [],
                                [("txDiffuse", 0, "rubber.dds"), ("txNormal", 1, "normal.dds"),
                                 ("txBlur", 3, "rolling.dds"), ("txNormalBlur", 4, "normal_blur.dds")])
            tree = model["root"]
            for corner, x in (("LF", 1), ("RF", -1)):
                matrix = np.eye(4)
                matrix[3, 0] = x
                v = np.zeros(3, kn5.VERTEX)
                v["pos"] = [(0, 0, .3), (0, .3, 0), (0, 0, -.3)]
                tread = kn5.Node(2, "rubber", 1, visible=1, vertices=v, indices=[0, 1, 2],
                                 material=2, bs_center=(0, 0, 0))
                tree.children.insert(0, kn5.Node(1, "WHEEL_"+corner, 1, matrix=matrix.ravel(), children=[tread]))
            textures = [(n, b) for n, _, b in model["textures"]]
            for filename, grey in (("rubber.dds", 40), ("rolling.dds", 55)):
                data = BytesIO()
                Image.new("RGBA", (4, 4), (grey, grey, grey, 140)).save(data, "DDS")
                textures.append((filename, data.getvalue()))
            kn5.write(path, textures, model["materials"]+[tyre], tree)
        raw, _ = garage.serve(self.ac, garage.appearance(self.ac, self.root.name, "red")["geometry"])
        size, = struct.unpack_from("<I", raw)
        right, left, body, _ = json.loads(raw[4:4+size])
        self.assertEqual(right.get("paint"), [[0, "tyres", [0, 3]]])
        self.assertEqual([b["paintStart"] for b in (body, right, left)], [0, 2, 3])
        out = garage.install(self.ac, paint_request(self.ac, self.root.name, (RED, [3])))
        copy = self.root.parent / out["id"]
        self.assertEqual(garage.read_data(copy), garage.read_data(self.root))
        for path in copy.glob("*.kn5"):
            model = kn5.read(path)
            right, left, body, _ = model["root"].children
            self.assertEqual(right.children[0].material, 2)
            self.assertEqual(body.material, 0)
            painted = model["materials"][left.children[0].material]
            self.assertEqual(painted.shader, "ksTyres")
            maps = {k: v for k, _, v in painted.maps}
            self.assertEqual(maps["txNormal"], "normal.dds")
            self.assertEqual(maps["txNormalBlur"], "normal_blur.dds")
            textures = {k: v for k, _, v in model["textures"]}
            for slot in ("txDiffuse", "txBlur"):
                r, g, b, a = Image.open(BytesIO(textures[maps[slot]])).getpixel((0, 0))
                self.assertGreater(r, 120)
                self.assertGreater(r, max(g, b))
                self.assertEqual(a, 140)

    def test_initial_colour_follows_the_skin_detail_beneath_the_livery(self):
        for skin, colour in (("red", "#A81228"), ("blue", "#185AD9")):
            Image.new("RGBA", (4, 4), colour+"00").save(self.root / "skins" / skin / "metal_detail.dds")
            panel, glass = garage.appearance(self.ac, self.root.name, skin)["materials"]
            self.assertEqual(panel.get("baseColor"), colour)
            self.assertNotIn("baseColor", glass)

    def test_stock_sound_bank_and_events_can_use_different_case(self):
        sfx = self.root / "sfx"
        (sfx / "bmw_m3_e30.bank").rename(sfx / "BMW_M3_E30.bank")
        (sfx / "GUIDs.txt").write_text("{1} bank:/BMW_M3_E30\n{2} event:/cars/bmw_M3_e30/engine_ext\n"
                                      "{3} event:/cars/bmw_m3_e30_gra/engine_ext\n")
        out = garage.install(self.ac, paint_request(self.ac, self.root.name, (RED, [0])))
        copied = self.root.parent / out["id"] / "sfx"
        self.assertTrue((copied / (out["id"]+".bank")).is_file())
        self.assertEqual((copied / "GUIDs.txt").read_text(),
                         "{1} bank:/"+out["id"]+"\n{2} event:/cars/"+out["id"]+"/engine_ext\n")

    def test_explicit_cover_replaces_an_opaque_skin_and_keeps_its_original_texture(self):
        from app import garagepaint
        mat = kn5.Material("EXT_Skin", "ksPerPixelMultiMap_damage_dirt", 0, 0, 0, [],
                           [("txDiffuse", 0, "skin.dds"), ("txDetail", 3, "Carbon.dds")])
        self.assertEqual(garagepaint.material_kind(mat), "body")
        coat = RED | {"cover": True}
        out = garage.install(self.ac, paint_request(self.ac, self.root.name, (coat, [0])))
        copy = self.root.parent / out["id"]
        materials = garage.appearance(self.ac, copy.name, "red")["materials"]
        surface, = [m for m in materials if m.get("coat") == coat]
        self.assertNotIn("livery.dds", surface["map"])
        self.assertIn("livery.dds", materials[0]["map"])

    def test_one_piece_keeps_livery_glass_geometry_and_physics_on_both_levels(self):
        before = garage._contents(self.root, "red")
        request = paint_request(self.ac, self.root.name, (BLUE, [1]))
        out = garage.install(self.ac, request)
        copy = self.root.parent / out["id"]
        self.assertEqual(garage.read_data(copy), garage.read_data(self.root))
        self.assertEqual(garage._contents(self.root, "red"), before)
        for file in copy.glob("*.kn5"):
            model = kn5.read(file)
            self.assertEqual(model["end"], model["size"])
            meshes = kn5.walk_meshes(model["root"])
            self.assertEqual(sum(m.indices.size for m in meshes), 15)
            self.assertEqual(next(m.material for m in meshes if m.name == "window"), 1)
            changed, = [m for m in meshes if m.material > 1]
            self.assertTrue(np.all(changed.vertices["pos"][changed.indices, 0] == 1))
            self.assertTrue(np.all(next(m for m in meshes if m.material == 0).vertices["pos"][:, 0] == -1))
            mat = model["materials"][changed.material]
            maps = {k: v for k, _, v in mat.maps}
            self.assertEqual(maps["txDiffuse"], "livery.dds")
            pixels = {k: v for k, _, v in model["textures"]}
            self.assertEqual(pixels["livery.dds"], b"alpha and decals")
            colour = np.array(Image.open(BytesIO(pixels[maps["txDetail"]])))
            np.testing.assert_allclose(colour.mean(axis=(0, 1))[:3], (24, 90, 217), atol=3)
            self.assertGreater(colour[:, :, 2].std(), 0)
        manifest = garage.appearance(self.ac, out["id"], "red")
        self.assertIn(BLUE, [m.get("coat") for m in manifest["materials"]])
        self.assertEqual(out, garage.install(self.ac, request))
        self.assertNotEqual(out["id"], garage.install(self.ac, paint_request(self.ac, self.root.name, (RED, [1])))["id"])

    def test_paint_and_aero_export_together_and_selected_colours_are_independent(self):
        req = paint_request(self.ac, self.root.name, (RED, [0]), (BLUE, [1])) | {"rear": "gt"}
        copy = self.root.parent / garage.install(self.ac, req)["id"]
        model = kn5.read(copy / "bmw_m3_e30.kn5")
        self.assertTrue(any("M2L_gt" in m.name for m in kn5.walk_meshes(model["root"])))
        coatings = garage.appearance(self.ac, copy.name, "red")["materials"]
        self.assertCountEqual([c["coat"] for c in coatings if "coat" in c], [RED, BLUE])
        shine = {c["coat"]["finish"]: dict((p[0], p[1]) for p in m.props)["ksSpecularEXP"]
                 for c, m in zip(coatings, model["materials"]) if "coat" in c}
        self.assertLess(shine["matte"], shine["metallic"])

    def test_split_lamp_retains_both_light_bindings_in_the_copy(self):
        lights = (b"[LIGHT_0]\r\nNAME=window ; lens\r\nCOLOR=2,3,4\r\n"
                  b"[BRAKE_0]\r\nNAME=window\r\nCOLOR=7,0,0\r\nOFF_COLOR=1,0,0\r\n[OTHER]\r\nX=1")
        original = self.root / "data/lights.ini"
        original.write_bytes(lights)
        for path in self.root.glob("*.kn5"):
            model = kn5.read(path)
            model["root"].children[1].indices = [0,1,2,4,5,6]
            kn5.write(path,[(k,b) for k,_,b in model["textures"]],model["materials"],model["root"])
        out = garage.install(self.ac,paint_request(self.ac,self.root.name,(BLUE,[3])))
        copy = self.root.parent / out["id"]
        added = kn5.read(copy / "bmw_m3_e30.kn5")["root"].children[-1].name.encode()
        data = (copy / "data/lights.ini").read_bytes()
        self.assertEqual(original.read_bytes(), lights)
        self.assertTrue(data.startswith(lights))
        self.assertIn(b"[LIGHT_1]\r\nNAME="+added+b" ; lens\r\nCOLOR=2,3,4", data)
        self.assertIn(b"[BRAKE_1]\r\nNAME="+added+b"\r\nCOLOR=7,0,0\r\nOFF_COLOR=1,0,0", data)
        self.assertEqual(data.count(b"[OTHER]"),1)
        self.assertEqual(data.count(added),2)

    def test_paint_one_skinned_island_preserves_bones_and_vertex_weights(self):
        path = self.root / "bmw_m3_e30.kn5"
        tree = kn5.read(path)["root"]
        pane = tree.children[-1]
        bones = kn5._s("bone") + np.eye(4,dtype="<f4").tobytes()
        vertices = [v.tobytes()+struct.pack("<8f",1,0,0,0,0,-1,-1,-1) for v in pane.vertices]
        mesh = (struct.pack("<i",3) + kn5._s("boot") + struct.pack("<i4Bi",0,1,1,1,0,1)
                + bones + struct.pack("<i",len(vertices)) + b"".join(vertices)
                + struct.pack("<i6Hiiff",6,0,1,2,4,5,6,1,0,0,100))
        path.write_bytes(path.read_bytes()[:-len(b"".join(kn5.node_bytes(pane)))]+mesh)
        out = garage.install(self.ac,paint_request(self.ac,self.root.name,(BLUE,[3])))
        raw = {}
        model = kn5.read(self.root.parent/out["id"]/path.name,bind_pose=True,skin_bytes=raw)
        body,stock,painted = model["root"].children
        self.assertEqual((body.material,stock.material,painted.material),(0,1,2))
        for node, start in ((stock,0),(painted,4)):
            self.assertIn(bones,raw[id(node)])
            for i, index in enumerate(node.indices):
                self.assertIn(vertices[start+i],raw[id(node)])
                np.testing.assert_array_equal(node.vertices[index]["pos"],pane.vertices[start+i]["pos"])
            self.assertEqual(len(node.indices),3)

    def test_paint_keeps_the_animated_shift_boot_byte_for_byte(self):
        path = self.root / "bmw_m3_e30.kn5"
        model = kn5.read(path)
        head = b"".join(kn5.header_bytes([(n, b) for n, _, b in model["textures"]], model["materials"]))
        tree = model["root"]
        boot = (struct.pack("<ii", 3, 4) + b"boot" + struct.pack("<i4Bi", 0, 1, 1, 1, 0, 1)
                + struct.pack("<i", 4) + b"bone" + np.eye(4, dtype="<f4").tobytes()
                + struct.pack("<i", 1) + bytes(44) + struct.pack("<8f", 1, 0, 0, 0, 0, -1, -1, -1)
                + struct.pack("<iiiff", 0, 1, 0, 0, 100))
        path.write_bytes(head + b"".join(kn5.node_bytes(tree, children=3))
                         + b"".join(b"".join(kn5.node_bytes(c)) for c in tree.children) + boot)
        out = garage.install(self.ac, paint_request(self.ac, self.root.name, (RED, [1])))
        changed = (self.root.parent / out["id"] / path.name).read_bytes()
        self.assertIn(boot, changed)
        self.assertNotEqual(path.read_bytes(), changed)

    def test_paint_only_car_does_not_need_an_e30_kit_or_e30_gear_ratios(self):
        custom = self.root.rename(self.root.parent / "other_car")
        (custom / "sfx/bmw_m3_e30.bank").rename(custom / "sfx/other_car.bank")
        (custom / "sfx/GUIDs.txt").write_text("{2} event:/cars/other_car/engine_ext\n")
        (custom / "data/drivetrain.ini").write_bytes(b"custom drivetrain")
        req = paint_request(self.ac, custom.name, (RED, [0, 1]))
        out = garage.install(self.ac, req)
        copy = custom.parent/out["id"]
        self.assertEqual(garage.read_data(copy), garage.read_data(custom))
        self.assertIn("cars/"+copy.name+"/", (copy / "sfx/GUIDs.txt").read_text())
        self.assertEqual(json.loads((copy/"ui/ui_car.json").read_text(encoding="utf-8"))["parent"], custom.name)
        self.assertTrue((copy / "sfx" / (copy.name+".bank")).is_file())
        with self.assertRaises(ValueError):
            garage.install(self.ac, req | {"front": "race"})

    def test_reopen_export_restores_original_regions_and_kit_without_stacking(self):
        request = paint_request(self.ac,self.root.name,(BLUE,[0]),(RED,[2]))
        request.update(front="club",rear="gt",final="short",exportMode="physics")
        installed = garage.install(self.ac,request)
        url = "/api/garage/"+installed["id"]+"/draft"
        draft, mime = garage.serve(self.ac,url)
        self.assertEqual(mime,"application/json")
        self.assertEqual(draft["source"],self.root.name)
        self.assertEqual((draft["front"],draft["rear"],draft["final"]),("club","gt","short"))
        self.assertEqual(draft["paint"]["geometry"],request["paint"]["geometry"])
        self.assertEqual([row["ids"] for row in draft["paint"]["layers"]],[[0],[2]])
        self.assertEqual(draft["paint"]["skin"],"red")
        self.assertNotIn("sourceHash",draft)
        visual = garage.install(self.ac,request | dict(exportMode="visual"))
        self.assertEqual(garage.serve(self.ac,"/api/garage/"+visual["id"]+"/draft")[0]["final"],"stock")
        (self.root/"bmw_m3_e30.kn5").write_bytes(b"other geometry")
        self.assertIn("error",garage.serve(self.ac,url)[0])

    def test_bad_values_and_stale_or_overlapping_masks_cannot_publish(self):
        for coat, ids in ((RED | {"color": "../file"}, [0]), (RED | {"gloss": 101}, [0]),
                          (RED | {"metal": True}, [0]), (BLUE, [-1]), (BLUE, [3]), (BLUE, [0, 0])):
            with self.subTest(coat=coat, ids=ids), self.assertRaises(ValueError):
                garage.install(self.ac, paint_request(self.ac, self.root.name, (coat, ids)))
        bad = paint_request(self.ac, self.root.name, (RED, [0]))
        bad["paint"]["geometry"] += "stale"
        with self.assertRaises(ValueError):
            garage.install(self.ac, bad)
        self.assertEqual(list(self.root.parent.iterdir()), [self.root])


if __name__ == "__main__":
    unittest.main()
