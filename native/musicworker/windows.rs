use super::*;
use std::{
    env,
    ffi::c_void,
    mem::size_of,
    path::Path,
    process::{Child, Command},
    ptr,
    sync::atomic::{AtomicU32, AtomicU8},
    time::{Duration, Instant},
};
use Ordering::{Acquire, Release};

#[link(name = "kernel32")]
extern "system" {
    fn CreateFileMappingW(
        file: *mut c_void,
        attrs: *const c_void,
        protect: u32,
        high: u32,
        low: u32,
        name: *const u16,
    ) -> *mut c_void;
    fn MapViewOfFile(
        handle: *mut c_void,
        access: u32,
        high: u32,
        low: u32,
        bytes: usize,
    ) -> *mut c_void;

}

// Both views live until this process exits. Session names come from Play.
// Only Lua writes playing and epoch. The worker publishes ack after a rewind.
#[repr(C)]
#[derive(Default)]
struct Control {
    ready: AtomicU32,
    playing: AtomicU32,
    epoch: AtomicU32,
    ack: AtomicU32,
    heartbeat: AtomicU32,
    song: AtomicU32,
    position_ms: AtomicU32,
    upcoming: AtomicU32,
    energy: AtomicU32,
    bass: AtomicU32,
    revision: AtomicU32,
    info: [[AtomicU8; 32]; 16],
}

impl Control {
    fn publish_radio(&self, info: &str) {
        // The game reads only stable even revisions. Leave room for NUL
        // and never cut a multi-byte artist name in the middle of a character.
        let limit = info.floor_char_boundary(511);
        self.revision.fetch_add(1, Ordering::AcqRel);
        for (dest, byte) in self
            .info
            .iter()
            .flatten()
            .zip(info[..limit].bytes().chain([0]))
        {
            dest.store(byte, Ordering::Relaxed);
        }
        self.revision.fetch_add(1, Release);
    }
}

fn mapping<T: Default>(name: &str) -> Option<*mut T> {
    let name = format!("Local\\{name}\0")
        .encode_utf16()
        .collect::<Vec<_>>();
    unsafe {
        let handle = CreateFileMappingW(
            -1isize as *mut _,
            ptr::null(),
            4,
            0,
            size_of::<T>() as u32,
            name.as_ptr(),
        );
        if handle.is_null() {
            return None;
        }
        let view = MapViewOfFile(handle, 0x000f001f, 0, 0, size_of::<T>()) as *mut T;
        // Keep both handles open until process exit. Wine loses the mapping's
        // name if we close the last handle before the track script connects.
        if view.is_null() {
            return None;
        }
        view.write(T::default());
        Some(view)
    }
}

fn run(mut game: Child, folder: &Path) -> Option<()> {
    let manifest = std::fs::read_to_string(folder.join("stream.txt")).ok()?;
    let mut lines = manifest.lines();
    let id = lines.next()?;
    if id.len() != 16 || !id.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    let mut files = vec![folder.parent()?.join("map2lap_song.ogg")];
    let mut station = None;
    for line in lines {
        if let Some(url) = line.strip_prefix("radio ") {
            if !url.starts_with("https://") || station.is_some() {
                return None;
            }
            station = Some(url.to_owned());
            continue;
        }
        let hash = line.strip_suffix(".ogg")?;
        if hash.len() != 64 || !hash.bytes().all(|b| b.is_ascii_hexdigit()) {
            return None;
        }
        files.push(folder.join(line));
    }
    let name = format!("AcTools.CSP.Limited.Map2Lap.Music.{id}");
    let ring = unsafe { &mut *mapping::<Ring>(&format!("{name}.pcm"))? };
    let control = unsafe { &*mapping::<Control>(&name)? };
    let live_radio = station.is_some();
    let mut tap = station.as_ref().and_then(|_| {
        let endpoint = folder.parent()?.join("live_audio.txt");
        if !endpoint.is_file() {
            return None;
        }
        let (tap, port) = radio::analysis(id).ok()?;
        std::fs::write(endpoint, port.to_string()).ok()?;
        Some(tap)
    });
    let mut rx = match station {
        Some(url) => radio::producer(url, move |info| control.publish_radio(info)),
        None => producer(files.clone()),
    };
    let mut player = Player::new();
    let mut meter = Meter::default();
    let mut epoch = 0;
    let start = Instant::now();
    let mut written = 0;
    // Feed silence while paused without advancing the decoder. Publish roughly
    // every 10 ms, but measure actual wall time so timer jitter cannot change pitch.
    let mut frames = [[0.; 2]; RATE as usize / 25];
    control.ready.store(1, Release);
    while let Ok(None) = game.try_wait() {
        let request = control.epoch.load(Acquire);
        if request != epoch {
            epoch = request;
            if !live_radio {
                rx = producer(files.clone());
            }
            player = Player::new();
            meter = Meter::default();
            control.song.store(0, Release);
            control.position_ms.store(0, Release);
            control.upcoming.store(0, Release);
            control.ack.store(epoch, Release);
        }
        let due = (start.elapsed().as_nanos() * RATE as u128 / 1_000_000_000) as u64;
        if due - written < (RATE / 100) as u64 {
            thread::sleep(Duration::from_millis(2));
            continue;
        }
        // Do not skip through the song to make up time spent suspended.
        let n = ((due - written) as usize).min(frames.len());
        written = due;
        if live_radio || control.playing.load(Acquire) != 0 {
            let before = player.offset;
            if !player.fill(&rx, &mut frames[..n]) {
                break;
            }
            if let Some(tap) = &mut tap {
                // Underflow pads the tail with silence. It must not be
                // mistaken for a quiet phrase during a station reconnect.
                tap.push(&frames[..n.min(player.offset.saturating_sub(before) as usize)]);
            }
        } else {
            frames[..n].fill([0.; 2]);
        }
        for &frame in &frames[..n] {
            meter.push(frame);
        }
        let (energy, bass) = meter.levels();
        control.energy.store(energy.to_bits(), Release);
        control.bass.store(bass.to_bits(), Release);
        ring.write(&frames[..n]);
        control
            .position_ms
            .store((player.offset * 1000 / RATE as u64) as u32, Release);
        control.upcoming.store(player.upcoming, Release);
        control.song.store(player.song, Release);
        control.heartbeat.fetch_add(1, Release);
    }
    control.ready.store(0, Release);
    Some(())
}

pub fn launch() {
    let mut args = env::args_os().skip(1);
    let Some(exe) = args.next() else { return };
    let Some(folder) = args.next() else { return };
    // Always launch AC first. A missing playlist or mapping leaves the track's
    // ordinary file player in charge. The weather worker watches the same AC PID.
    let Ok(game) = Command::new(exe).spawn() else {
        return;
    };
    if args.next().is_some_and(|s| s == "--weather") {
        if let Ok(path) = env::current_exe() {
            let _ = Command::new(path.with_file_name("weather-worker.exe"))
                .arg(game.id().to_string())
                .spawn();
        }
    }
    run(game, Path::new(&folder));
}
