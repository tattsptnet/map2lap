// Developer bridge to the live game's generator and ride frames, including its loop orientation.
import { extname, join } from "node:path";
import { pathToFileURL } from "node:url";

const [project, source] = process.argv.slice(2);
const load = (name: string) => import(pathToFileURL(join(project, "src", name)).href);

async function bakeAudio() {
    const { ffmpegDecodeArgs } = await load("analysis/pcm_loader.ts");
    const { bake } = await load("server/analyze_bake.ts");
    const { layoutSeedFromAudioBytes } = await load("audio_content_seed.ts");
    const { computeAnalysisVersion } = await load("server/version.ts");
    const decode = Bun.spawn(["ffmpeg", "-v", "error", ...ffmpegDecodeArgs(source, "pipe:1")],
        { stdout: "pipe", stderr: "inherit" });
    const pcm = await new Response(decode.stdout).arrayBuffer();
    if (await decode.exited !== 0) throw new Error("Could not decode the song");
    const seed = await layoutSeedFromAudioBytes(await Bun.file(source).arrayBuffer());
    const analysisVersion = await computeAnalysisVersion(join(project, "src/analysis"));
    return bake({ analysisVersion }, new Uint8Array(pcm), undefined, undefined, seed).trackFile;
}

const file = extname(source).toLowerCase() === ".json" ? await Bun.file(source).json() : await bakeAudio();
if (file?.format !== "godosurf-track/2" || !(file.ride?.curve_points?.length >= 2))
    throw new Error("Expected a version 2 ride with curve points");
const { RideView, makeFrame } = await load("game/ride_loader.ts");
const ride = new RideView(file);
if (!Number.isFinite(ride.length) || ride.length <= 0) throw new Error("Invalid ride length");
const frame = makeFrame();
const rows = [];
// A metre is shorter than a car's wheelbase; the collision surface follows the bend between its axles.
const segments = Math.ceil(ride.length);
for (let i = 0; i <= segments; i++) {
    const d = ride.length * (i / segments);
    ride.frameAt(d, frame);
    const side = frame.right.multiplyScalar(ride.halfWidthAt(d));
    rows.push([d, ...frame.pos.toArray(), ...side.toArray(), ...frame.up.toArray()]);
}
await Bun.write(Bun.stdout, JSON.stringify(rows));
