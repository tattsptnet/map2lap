import {useEffect, useRef, useState} from "react";
import {get, post} from "../api";
import {KIND_LABELS} from "../musicSettings";
import type {MusicTrack} from "../types";
import styles from "./DeleteSongTrack.module.css";

interface Asked {name: string; title: string; song: string; others: string[]; songFile: boolean; answer: (gone: boolean) => void}

const label = (track: MusicTrack) => `${KIND_LABELS[track.kind]} · ${track.preset_label}`;

/** Asks before a song track is deleted, and whether the song's other tracks and the song itself go with it. */
function DeleteDialog({asked, close}: {asked: Asked; close: (gone: boolean) => void}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [tracks, setTracks] = useState(false);
  const [file, setFile] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);

  const remove = async () => {
    setBusy(true);
    const reply = await post<{deleted: boolean}>("/api/delete", {name: asked.name, song_tracks: tracks, song_file: file});
    if (reply.error) alert(reply.error);
    close(!reply.error || !!reply.deleted);
  };

  const {others} = asked;
  return <dialog ref={dialog} className={styles.dialog} aria-labelledby="delete-song-title"
    onCancel={event => { event.preventDefault(); if (!busy) close(false); }}>
    <h2 id="delete-song-title">Delete “{asked.title}”?</h2>
    <p>It is removed from Assetto Corsa. This cannot be undone.</p>
    {others.length > 0 && <label className={styles.check}>
      <input type="checkbox" checked={tracks} disabled={busy} onChange={event => setTracks(event.target.checked)} />
      <span>{others.length === 1 ? "Also delete the other track of this song" : `Also delete the ${others.length} other tracks of this song`}
        <small>{others.join(", ")}</small></span>
    </label>}
    {asked.songFile && <label className={styles.check}>
      <input type="checkbox" checked={file} disabled={busy} onChange={event => setFile(event.target.checked)} />
      <span>Also delete the song
        <small>“{asked.song}” leaves the song list.{others.length > 0 && !tracks && " Its other tracks keep their music."}</small></span>
    </label>}
    <footer className={styles.footer}>
      <button type="button" disabled={busy} onClick={() => close(false)}>Cancel</button>
      <button type="button" className={styles.delete} disabled={busy} onClick={() => void remove()}>{busy ? "Deleting …" : "Delete"}</button>
    </footer>
  </dialog>;
}

/** The delete question for song tracks: ask resolves to whether the track is gone, dialog is drawn by the page. */
export function useDeleteSongTrack() {
  const [asked, setAsked] = useState<Asked | null>(null);
  const ask = async (name: string, title: string) => {
    const reply = await get<{tracks?: MusicTrack[]}>("/api/music/tracks");
    const installed = reply?.tracks ?? [];
    const own = installed.find(track => track.name === name);
    const others = own ? installed.filter(track => track.song_id === own.song_id && track !== own).map(label) : [];
    return new Promise<boolean>(answer => setAsked({name, title, song: own?.title ?? title, others, songFile: !!own?.song_file, answer}));
  };
  const close = (gone: boolean) => {
    asked?.answer(gone);
    setAsked(null);
  };
  return {ask, dialog: asked && <DeleteDialog asked={asked} close={close} />};
}
