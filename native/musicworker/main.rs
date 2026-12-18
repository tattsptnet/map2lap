//! One CSP stream for the whole drive. Decode on a separate thread so opening
//! the next Vorbis file cannot block the audio clock or the game's frame.
use lewton::inside_ogg::OggStreamReader;
use std::{
    fs::File,
    io::BufReader,
    path::PathBuf,
    sync::{
        atomic::{AtomicU64, Ordering},
        mpsc::{self, Receiver, SyncSender},
    },
    thread,
};

mod radio;
#[cfg(test)]
mod tests;
#[cfg(windows)]
mod windows;

type Frame = [f32; 2];
const RATE: u32 = 48000;
const CAPACITY: usize = 30720;

// CSP's CEF audio transport, https://github.com/ac-custom-shaders-patch/acc-cef-layer
// src/web_layer.cpp. 64-byte header followed by interleaved stereo floats.
// The byte count is cumulative, even when a write straddles the end of the ring.
#[repr(C)]
struct Ring {
    header: [u32; 6],
    bytes: AtomicU64,
    reserved: [u32; 8],
    samples: [Frame; CAPACITY],
}

impl Default for Ring {
    fn default() -> Self {
        Self {
            // PCM float (5), 40 ms packet size and 20 ms target read gap in bytes.
            header: [RATE, 2, 5, RATE / 25, RATE / 25 * 4, 0],
            bytes: AtomicU64::new(0),
            reserved: [0; 8],
            samples: [[0.; 2]; CAPACITY],
        }
    }
}

impl Ring {
    fn write(&mut self, frames: &[Frame]) {
        let bytes = self.bytes.load(Ordering::Relaxed);
        let start = (bytes / 8) as usize % CAPACITY;
        let first = frames.len().min(CAPACITY - start);
        self.samples[start..start + first].copy_from_slice(&frames[..first]);
        self.samples[..frames.len() - first].copy_from_slice(&frames[first..]);
        self.bytes
            .store(bytes + frames.len() as u64 * 8, Ordering::Release);
    }
}

// Carry fractional phase across Vorbis packet boundaries, including for
// 44.1 kHz songs. Reset it only when the input changes.
struct Converter {
    rate: u32,
    phase: u32,
    previous: Option<Frame>,
}

impl Converter {
    fn new(rate: u32) -> Self {
        Self {
            rate,
            phase: 0,
            previous: None,
        }
    }

    fn push(&mut self, frame: Frame, mut emit: impl FnMut(Frame)) {
        let last = self.previous.replace(frame).unwrap_or(frame);
        while self.phase < RATE {
            let t = self.phase as f32 / RATE as f32;
            emit(std::array::from_fn(|i| last[i] + t * (frame[i] - last[i])));
            self.phase += self.rate;
        }
        self.phase -= RATE;
    }
}

struct Block {
    song: u32,
    upcoming: u32,
    offset: u64,
    samples: Vec<Frame>,
}

// About five seconds ahead at normal packet sizes, independent of song length.
const BLOCK: usize = RATE as usize / 10;
enum End {
    Complete,
    Failed,
    Cancelled,
}

fn decode(path: &PathBuf, song: u32, upcoming: u32, tx: &SyncSender<Block>) -> End {
    let Ok(file) = File::open(path) else {
        return End::Failed;
    };
    let Ok(mut reader) = OggStreamReader::new(BufReader::new(file)) else {
        return End::Failed;
    };
    let rate = reader.ident_hdr.audio_sample_rate;
    // Reject invalid headers before a single sample could expand to a huge buffer.
    if !(8000..=192000).contains(&rate) {
        return End::Failed;
    }
    let mut converter = Converter::new(rate);
    let mut samples = Vec::with_capacity(BLOCK);
    let mut offset = 0;
    loop {
        let packet = reader.read_dec_packet_generic::<Vec<Vec<f32>>>();
        let Ok(packet) = packet else {
            return End::Failed;
        };
        if let Some(channels) = &packet {
            let Some(left) = channels.first() else {
                return End::Failed;
            };
            let right = channels.get(1).unwrap_or(left);
            for (&l, &r) in left.iter().zip(right) {
                converter.push([l, r], |frame| samples.push(frame));
            }
        }
        if samples.len() >= BLOCK || packet.is_none() && !samples.is_empty() {
            let count = samples.len();
            if tx
                .send(Block {
                    song,
                    upcoming,
                    offset,
                    samples,
                })
                .is_err()
            {
                return End::Cancelled;
            }
            offset += count as u64;
            samples = Vec::with_capacity(BLOCK);
        }
        if packet.is_none() {
            return if offset > 0 {
                End::Complete
            } else {
                End::Failed
            };
        }
    }
}

fn producer(files: Vec<PathBuf>) -> Receiver<Block> {
    use std::hash::{BuildHasher, RandomState};
    let (tx, rx) = mpsc::sync_channel(50);
    thread::spawn(move || {
        // The generator already randomized the first alternative. Keep playlist
        // indices stable for the radio and light curves when a file fails.
        let mut choices: Vec<_> = (0..files.len()).collect();
        let mut current = 0;
        while !choices.is_empty() {
            let next = if choices.len() == 1 {
                0
            } else {
                let pick = RandomState::new().hash_one(current) as usize % (choices.len() - 1);
                if pick >= current {
                    pick + 1
                } else {
                    pick
                }
            };
            let index = choices[current];
            match decode(&files[index], index as u32, choices[next] as u32, &tx) {
                End::Cancelled => break,
                End::Complete => current = next,
                End::Failed => {
                    if index == 0 {
                        break;
                    }
                    choices.remove(current);
                    current = next - usize::from(next > current);
                }
            }
        }
    });
    rx
}

#[derive(Default)]
struct Player {
    block: Option<Block>,
    song: u32,
    upcoming: u32,
    offset: u64,
}

impl Player {
    fn new() -> Self {
        Self::default()
    }

    fn fill(&mut self, rx: &Receiver<Block>, mut out: &mut [Frame]) -> bool {
        while !out.is_empty() {
            if self.block.is_none() {
                let block = match rx.try_recv() {
                    Ok(block) => block,
                    Err(mpsc::TryRecvError::Empty) => {
                        out.fill([0.; 2]);
                        return true;
                    }
                    Err(mpsc::TryRecvError::Disconnected) => return false,
                };
                self.song = block.song;
                self.upcoming = block.upcoming;
                self.offset = block.offset;
                self.block = Some(block);
            }
            let block = self.block.as_ref().unwrap();
            let rest = &block.samples[(self.offset - block.offset) as usize..];
            let n = rest.len().min(out.len());
            out[..n].copy_from_slice(&rest[..n]);
            self.offset += n as u64;
            out = &mut out[n..];
            if n == rest.len() {
                self.block = None
            }
        }
        true
    }
}

#[cfg(windows)]
fn main() {
    windows::launch();
}

/// Rolling stereo power, measured at the playback clock before game volume.
#[derive(Default)]
struct Meter {
    low: Frame,
    power: f32,
    bass: f32,
}

impl Meter {
    fn push(&mut self, frame: Frame) {
        // One-pole bass split near 150 Hz at 48 kHz. Average each channel's
        // power separately so out-of-phase stereo cannot cancel a beat.
        let mut power = 0.;
        let mut bass = 0.;
        for (low, x) in self.low.iter_mut().zip(frame) {
            *low += 0.01945 * (x - *low);
            power += x * x;
            bass += *low * *low;
        }
        // 200 ms follows a beat without responding to individual wave cycles.
        let gain = 5. / RATE as f32;
        self.power += gain * (power * 0.5 - self.power);
        self.bass += gain * (bass * 0.5 - self.bass);
    }

    fn levels(&self) -> (f32, f32) {
        // RMS of -10 dBFS represents a loud master. Avoid ratios in silence.
        let energy = (self.power.sqrt() * 3.16).min(1.);
        let share = (self.bass / self.power.max(1e-6)).min(1.);
        (energy, share)
    }
}
