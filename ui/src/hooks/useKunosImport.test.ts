import {expect, test} from "bun:test";
import {kunosLayout} from "./useKunosImport";

test("the Editor's Kunos file name names the track folder and its layout", () => {
  expect(kunosLayout("ks_vallelunga~club_circuit")).toEqual({track: "ks_vallelunga", layout: "club_circuit"});
  expect(kunosLayout("magione~")).toEqual({track: "magione", layout: ""});
  expect(kunosLayout("")).toBeNull();
});
