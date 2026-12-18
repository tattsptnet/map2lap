import {expect, test} from "bun:test";
import {TrackEdits, type Removed} from "./edits";
import {tree, json, server, settle, started} from "./edits.fixture";

test("a late answer never brings an older list back: the newer one follows with the new revision", async () => {
  const {s, edits} = await started();
  edits.remove([tree(1)]);
  edits.saveNow();
  await settle();
  expect(s.asked).toHaveLength(1);
  edits.remove([tree(2)]);
  edits.saveNow();                      // (one at a time: it waits for the answer)
  await settle();
  expect(s.asked).toHaveLength(1);
  s.asked[0].answer(json({revision: 4}));
  await settle();
  await settle();
  expect(s.asked).toHaveLength(2);
  expect(s.asked[1].body.revision).toBe(4);
  expect(s.asked[1].body.deleted).toHaveLength(2);
  s.asked[1].answer(json({revision: 5}));
  await settle();
  await settle();
  expect(edits.state().save).toBe("saved");
});

test("a conflict stops the saving and the changes until read again", async () => {
  const {s, edits} = await started();
  edits.remove([tree(1)]);
  edits.saveNow();
  await settle();
  s.asked[0].answer(json({error: "changed"}, 409));
  await settle();
  await settle();
  expect(edits.state().save).toBe("stuck");
  expect(edits.canEdit()).toBe(false);
  edits.remove([tree(2)]);
  expect(edits.state().removed).toHaveLength(1);
  await edits.start();
  expect(edits.state().removed).toEqual([]);
  expect(edits.canEdit()).toBe(true);
});

test("a failed save stays to be saved", async () => {
  const {s, edits} = await started();
  edits.remove([tree(1)]);
  edits.saveNow();
  await settle();
  s.asked[0].answer(json({error: "no disk"}, 500));
  await settle();
  await settle();
  expect(edits.state().save).toBe("failed");
  expect(edits.state().error).toBe("no disk");
  edits.saveNow();
  await settle();
  expect(s.asked).toHaveLength(2);
});

test("stopping saves what is left, and asks the browser to finish it", async () => {
  const seen: RequestInit[] = [];
  const edits = new TrackEdits("t", (_url, options) => {
    if (!options) return Promise.resolve(json({base: "b", revision: 0, deleted: []}));
    seen.push(options);
    return Promise.resolve(json({revision: 1}));
  });
  edits.bind("b");
  await edits.start();
  edits.remove([tree(1)]);
  edits.stop();
  await settle();
  expect(seen).toHaveLength(1);
  expect(seen[0].keepalive).toBe(true);
});

test("a list of another build than the view shows changes nothing, whichever came first", async () => {
  const late = server(), first = new TrackEdits("t", late.send);
  await first.start();                  // (the list is there, the view not yet)
  expect(first.canEdit()).toBe(false);
  first.remove([tree(1)]);
  expect(first.state().removed).toEqual([]);
  first.bind("older");
  expect(first.viewBehind()).toBe(true);
  expect(first.state().save).toBe("stuck");
  first.bind("b");                      // (the view loaded the track again)
  expect(first.state().save).toBe("saved");
  expect(first.state().error).toBeNull();
  first.remove([tree(1)]);
  expect(first.state().removed).toHaveLength(1);
});

test("a save sends the state of the file the view shows", async () => {
  const {s, edits} = await started();
  edits.remove([tree(1)]);
  edits.saveNow();
  await settle();
  expect((s.asked[0].body as unknown as {base: string}).base).toBe("b");
});

test("a page closing with a save under way doesn't wait: its save goes at once, naming the other", async () => {
  const {s, edits} = await started();
  edits.remove([tree(1)]);
  edits.saveNow();
  await settle();
  edits.remove([tree(2)]);
  edits.saveNow(true);
  await settle();
  expect(s.asked).toHaveLength(2);
  const [one, two] = s.asked.map(a => a.body as unknown as {id: string; unanswered: string[]; deleted: Removed[]});
  expect(two.unanswered).toEqual([one.id]);
  expect(two.deleted).toHaveLength(2);
});

test("an answer lost on the way: the next save names it, and goes through", async () => {
  const send = (_url: string, options?: RequestInit) => {
    if (!options) return Promise.resolve(json({base: "b", revision: 3, deleted: []}));
    bodies.push(JSON.parse(String(options.body)));
    return bodies.length === 1 ? Promise.reject(new Error("connection lost")) : Promise.resolve(json({revision: 5}));
  };
  const bodies: {id: string; unanswered: string[]; revision: number}[] = [];
  const edits = new TrackEdits("t", send);
  edits.bind("b");
  await edits.start();
  edits.remove([tree(1)]);
  edits.saveNow();
  await settle();
  expect(edits.state().save).toBe("failed");
  edits.saveNow();
  await settle();
  await settle();
  expect(bodies[1].unanswered).toEqual([bodies[0].id]);
  expect(edits.state().save).toBe("saved");
});

test("a change that can't ever go through is taken back alone; earlier changes and their Undo stay, nothing is locked", async () => {
  const {s, edits} = await started();
  edits.remove([tree(1)]);
  edits.saveNow();
  await settle();
  s.asked[0].answer(json({revision: 1}));
  await settle();
  edits.remove([tree(2)]);
  edits.saveNow();
  await settle();
  s.asked[1].answer(json({error: "no object to delete"}, 400));
  await settle();
  await settle();
  expect(edits.state().save).toBe("saved");
  expect(edits.state().refused?.message).toBe("no object to delete");
  expect(edits.state().removed.map(r => r.id)).toEqual([tree(1).id]);
  expect(edits.state().canUndo).toBe(true);
  expect(edits.canEdit()).toBe(true);
});

test("a conflict with another tab or a build still stops for reading again", async () => {
  const {s, edits} = await started();
  edits.remove([tree(1)]);
  edits.saveNow();
  await settle();
  s.asked[0].answer(json({error: "changed"}, 409));
  await settle();
  await settle();
  expect(edits.state().save).toBe("stuck");
});

test("the revision of what is saved, none while it can't get there", async () => {
  const {s, edits} = await started();
  expect(await edits.saved()).toBe(3);
  edits.remove([tree(1)]);
  edits.saveNow();
  await settle();
  s.asked[0].answer(json({error: "no disk"}, 500));
  await settle();
  await settle();
  expect(await edits.saved()).toBeNull();
});

test("a draft refusal cannot acknowledge the edit it rolled back", async () => {
  const {s, edits} = await started();
  edits.remove([tree(1)]);
  edits.saveNow();
  const saving = edits.saved();
  await settle();
  s.asked[0].answer(json({error: "no object to delete"}, 400));
  expect(await saving).toBeNull();
  expect(edits.state().save).toBe("saved");
  expect(edits.state().removed).toEqual([]);
});

test("a change undone before it went out sends only its Redo step: the draft is as the server has it", async () => {
  const {s, edits} = await started();
  edits.remove([tree(1)]);
  edits.undo();
  expect(edits.state().save).toBe("waiting");
  edits.saveNow();
  await settle();
  expect(s.asked).toHaveLength(1);
  const body = s.asked[0].body as unknown as {deleted: unknown[]; history: {past: string[]; future: string[]}};
  expect([body.deleted, body.history.past, body.history.future.length]).toEqual([[], [], 1]);
  s.asked[0].answer(json({revision: 4, meshes: []})); await settle();
  expect(edits.state().save).toBe("saved");
});

test("returning a rotated object to its original pose refreshes the exact source vertices", async () => {
  const {s, edits} = await started();
  const house = {id: "tile#0", x: 0, y: 0, z: 0, turn: 5, scale: 1};
  const answers: (ReadonlySet<number> | null | undefined)[] = [];
  edits.setOnMeshes((_meshes, _revision, _more, _trees, previewed) => answers.push(previewed));
  for (const [i, turn] of [5, 0].entries()) {
    edits.place([{...house, turn}], undefined, new Set([3]));
    edits.saveNow();
    s.asked[i].answer(json({revision: 4+i, meshes: [3]}));
    await settle();
  }
  expect(answers).toEqual([new Set([3]), null]);
  edits.stop();
});

test("a local transform during Undo still reconciles the mesh that Undo changed", async () => {
  const {s, edits} = await started();
  const house = {id: "tile#0", x: 0, y: 1, z: 0, turn: 0, scale: 1};
  const answers: (ReadonlySet<number> | null | undefined)[] = [];
  edits.setOnMeshes((_meshes, _revision, _more, _trees, previewed) => answers.push(previewed));
  edits.place([house], undefined, new Set([3]));
  edits.saveNow();
  s.asked[0].answer(json({revision: 4, meshes: [3]}));
  await settle();
  edits.undo();
  edits.saveNow();
  edits.place([{...house, y: 2}], undefined, new Set([3]));
  s.asked[1].answer(json({revision: 5, meshes: [3]}));
  await settle();
  s.asked[2].answer(json({revision: 6, meshes: [3]}));
  await settle();
  expect(answers).toEqual([new Set([3]), null, null]);
  edits.stop();
});

test("a confirmed revision sends only changed sections; Undo after a lost reply sends the complete intended draft", async () => {
  const bodies: Record<string, unknown>[] = [];
  const edits = new TrackEdits("t", async (_url, options) => {
    if (!options) return json({base: "b", revision: 3, edits_patch: true, deleted: []});
    bodies.push(JSON.parse(String(options.body)));
    if (bodies.length === 2) throw Error("lost reply");
    return json({revision: bodies.length + 3});
  });
  edits.bind("b");
  await edits.start();
  edits.remove([tree(1)]);
  edits.saveNow(); await settle();
  expect(bodies[0]).toMatchObject({patch: true, deleted: [tree(1)], revision: 3});
  expect(bodies[0]).not.toHaveProperty("models");
  edits.remove([tree(2)]);
  edits.saveNow(); await settle();
  edits.undo();
  edits.saveNow(); await settle();
  expect(bodies[2]).not.toHaveProperty("patch");
  expect(bodies[2]).toMatchObject({deleted: [tree(1)], models: [], unanswered: [bodies[1].id]});
  expect(edits.state().save).toBe("saved");
});

test("an interrupted success response cannot confirm a patch or lose a subsequent Undo", async () => {
  const bodies: Record<string, unknown>[] = [];
  const edits = new TrackEdits("t", async (_url, options) => {
    if (!options) return json({base: "b", revision: 3, edits_patch: true, deleted: []});
    bodies.push(JSON.parse(String(options.body)));
    return bodies.length === 1 ? new Response('{"revision":') : json({revision: 5});
  });
  edits.bind("b"); await edits.start();
  edits.remove([tree(1)]); edits.saveNow(); await settle();
  expect(edits.state().save).toBe("failed");
  edits.undo(); edits.saveNow(); await settle();
  expect(bodies[1]).toMatchObject({revision: 3, deleted: [], unanswered: [bodies[0].id]});
  expect(edits.state().save).toBe("saved");
});

test("moving an object to the end of a large placement list sends its new pose and the retained range", async () => {
  const poses = Array.from({length: 50}, (_, i) => ({id: "model#" + i, x: i, y: 1, z: 0, scale: 1, turn: 0}));
  const bodies: Record<string, unknown>[] = [];
  const edits = new TrackEdits("t", async (_u, options) => {
    if (!options) return json({base: "b", revision: 1, deleted: [], edits_patch: true, edits_list_parts: true, placed: poses});
    bodies.push(JSON.parse(String(options.body))); return json({revision: 1 + bodies.length});
  });
  edits.bind("b"); await edits.start();
  const moved = {...poses[0], turn: 5};
  edits.place([moved]); edits.saveNow(); await settle();
  expect(bodies[0]).not.toHaveProperty("placed");
  expect(bodies[0].list_parts).toEqual({placed: [{start: 1, count: 49}, {add: [moved]}]});
  edits.undo(); edits.saveNow(); await settle();
  expect(bodies[1].list_parts).toEqual({placed: [{add: [poses[0]]}, {start: 0, count: 49}]});
});
