import {useState} from "react";
import {post} from "../api";
import {PlayDialog} from "../components/PlayDialog";
import {DEFAULT_WEATHER} from "../editor/scene/weather";
import type {WeatherOptions} from "../editor/scene/weather";
import type {SongDrive, TimedMode} from "../types";

const STARTING_MS = 5000;       // how long Play stays "Starting …": AC's window takes a while, the server answers at once
export type RadioDrive = {station: string};
export type TestTrack = {name:string; title:string; timedMode?:TimedMode};
type GarageDrive = {tracks:TestTrack[]; remember:(name:string)=>void};
export type SessionMode = "practice" | "hotlap" | "race";
export type GripEdits = {preset?: string; start?: number; variation?: number};
export type PlaySession = {car: string; clock?: number; grip?: string | GripEdits; weather: WeatherOptions; session: SessionMode; laps?: number;
  music_no_damage?: boolean; music_no_fuel?: boolean; music_traffic?: boolean; music_oncoming?: boolean;
  music_density?: string; music_speed?: string;
  ai?: {opponents: number; strength: number; aggression: number; car: string; recalculate?: boolean; useInstalled?: string}};

/** Start AC with the chosen session, car and conditions. */
export function usePlay(musicOptions?: {music_balance: number; music_shuffle: boolean; music_off: boolean}) {
  const [starting, setStarting] = useState(false);
  const [asking, setAsking] = useState<{name: string; garage?:GarageDrive; song?: SongDrive; live?: RadioDrive; initialCar?: string; skin?: string; layout?: string; timedMode?: TimedMode; clock?: number; weather: WeatherOptions; saving: boolean; saveFailed: boolean} | null>(null);

  const choose = (track: string | {name: string; initialCar: string; skin: string; garage:GarageDrive} | {name: string; song: SongDrive} | {name: string; layout: string} | {name: string; live: RadioDrive; initialCar?: string}, timedMode?: TimedMode, clock?: number, weather: WeatherOptions = DEFAULT_WEATHER,
    saving?: Promise<string | null>) => {
    const request = {...(typeof track === "string" ? {name: track} : track), timedMode, clock, weather: {...weather}, saving: !!saving, saveFailed: false};
    setAsking(request);
    if (saving) void saving.then(saved => setAsking(current => current === request
      ? {...current, name: saved ?? current.name, saving: false, saveFailed: saved === null} : current),
    () => setAsking(current => current === request ? {...current, saving: false, saveFailed: true} : current));
  };

  const start = async (session: PlaySession) => {
    const result = await post<{ok: boolean; lane: "manual" | "failed"; token: string}>(
      asking?.layout === undefined ? "/api/play" : "/api/kunos/play", {name: asking?.name, layout: asking?.layout, ...session,
        ...(asking?.skin && asking.initialCar === session.car && {skin: asking.skin}),
        ...(asking?.song && musicOptions),
        ...(asking?.live && {music_live: asking.live, music_balance: musicOptions?.music_balance})});
    if (result.ok) {
      setAsking(null);
      setStarting(true);
      setTimeout(() => setStarting(false), STARTING_MS);
    }
    return result;
  };

  return {starting, choose, choosing: !!asking,
    dialog: asking && <PlayDialog name={asking.name} layout={asking.layout} song={asking.song} radio={!!asking.live}
      testTracks={asking.garage?.tracks} onTrack={track => {
        asking.garage?.remember(track.name);
        setAsking({...asking,name:track.name,timedMode:track.timedMode});
      }}
      timedMode={asking.timedMode} initialCar={asking.initialCar} initialClock={asking.clock} initialWeather={asking.weather} saving={asking.saving}
      saveFailed={asking.saveFailed} onStart={start} onCancel={() => setAsking(null)} />};
}
