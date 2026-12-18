//! An indefinite MP3 stream. Network reads and reconnection stay off the PCM clock.
use super::*;
use std::io::Read;

// Never block the audio clock on the Route planner. The analysis thread
// forwards mono PCM to the session watcher on this machine only.
pub(super) struct Tap {
    tx: SyncSender<Vec<u8>>,
    samples: Vec<u8>,
}

impl Tap {
    pub(super) fn push(&mut self, frames: &[Frame]) {
        for &[l, r] in frames {
            let mono = ((l + r) * 16384.).round() as i16;
            self.samples.extend_from_slice(&mono.to_le_bytes());
            if self.samples.len() == 2 * BLOCK {
                let full = std::mem::replace(&mut self.samples, Vec::with_capacity(2 * BLOCK));
                let _ = self.tx.try_send(full);
            }
        }
    }
}

pub(super) fn analysis(id: &str) -> std::io::Result<(Tap, u16)> {
    use std::{io::Write, net::TcpListener, time::Duration};
    let listener = TcpListener::bind(("127.0.0.1", 0))?;
    let port = listener.local_addr()?.port();
    let key = id.to_owned();
    // The local analysis can take several seconds on a busy CPU. Keep
    // up to two ten-second batches before dropping data.
    let (tx, rx) = mpsc::sync_channel::<Vec<u8>>(20 * RATE as usize / BLOCK);
    thread::spawn(move || {
        for client in listener.incoming() {
            let Ok(mut client) = client else { break };
            let mut token = [0; 16];
            let timeout = Some(Duration::from_secs(2));
            if client.set_read_timeout(timeout).is_err()
                || client.set_write_timeout(timeout).is_err()
                || client.read_exact(&mut token).is_err()
                || token != key.as_bytes()
                || client.write_all(&[1]).is_err()
            {
                continue;
            }
            while let Ok(block) = rx.recv() {
                if client.write_all(&block).is_err() {
                    break;
                }
            }
        }
    });
    Ok((
        Tap {
            tx,
            samples: Vec::with_capacity(2 * BLOCK),
        },
        port,
    ))
}

// ICY inserts a block after each metaint audio bytes. A zero length
// repeats the previous title, an explicit empty StreamTitle clears it.
pub(super) struct Icy<R, F> {
    input: R,
    interval: usize,
    left: usize,
    update: F,
}

impl<R: Read, F: FnMut(String)> Icy<R, F> {
    pub(super) fn new(input: R, interval: usize, update: F) -> Self {
        Self {
            input,
            interval,
            left: interval,
            update,
        }
    }
}

impl<R: Read, F: FnMut(String)> Read for Icy<R, F> {
    fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
        if self.interval == 0 || buf.is_empty() {
            return self.input.read(buf);
        }
        if self.left == 0 {
            let mut size = [0];
            self.input.read_exact(&mut size)?;
            if size[0] != 0 {
                let mut bytes = vec![0; usize::from(size[0]) * 16];
                self.input.read_exact(&mut bytes)?;
                let text = std::str::from_utf8(&bytes)
                    .map(str::to_owned)
                    .unwrap_or_else(|_| bytes.iter().copied().map(char::from).collect());
                (self.update)(text.trim_end_matches('\0').replace(char::is_control, " "));
            }
            self.left = self.interval;
        }
        let limit = buf.len().min(self.left);
        let n = self.input.read(&mut buf[..limit])?;
        self.left -= n;
        Ok(n)
    }
}

pub(super) fn decode_mp3(mut input: impl Read, tx: &SyncSender<Block>, offset: &mut u64) {
    let mut decoder = nanomp3_core::Decoder::new();
    let mut pcm = [0f32; nanomp3_core::MAX_SAMPLES_PER_FRAME];
    let mut converter = Converter::new(0);
    // Keep several complete frames for sync after starting mid-packet.
    let mut bytes = [0u8; 16384];
    let mut used = 0;
    let mut samples = Vec::with_capacity(BLOCK);
    loop {
        let n = match input.read(&mut bytes[used..]) {
            Ok(n) => n,
            Err(_) => break,
        };
        used += n;
        let mut start = 0;
        while start < used && (n == 0 || used - start >= bytes.len() / 2) {
            let (consumed, result) = decoder.decode(&bytes[start..used], &mut pcm);
            if consumed == 0 {
                return;
            }
            start += consumed;
            let Ok(info) = result else { continue };
            if info.sample_rate == 0 {
                continue;
            }
            if info.sample_rate != converter.rate {
                converter = Converter::new(info.sample_rate);
            }
            let channels = info.channels.num() as usize;
            for pair in pcm.chunks_exact(channels).take(info.samples_produced) {
                converter.push([pair[0], pair[channels - 1]], |s| samples.push(s));
                if samples.len() >= BLOCK {
                    let rest = samples.split_off(BLOCK);
                    if tx
                        .send(Block {
                            song: 0,
                            upcoming: 0,
                            offset: *offset,
                            samples,
                        })
                        .is_err()
                    {
                        return;
                    }
                    *offset += BLOCK as u64;
                    samples = rest;
                    samples.reserve(BLOCK);
                }
            }
        }
        if n == 0 {
            break;
        }
        bytes.copy_within(start..used, 0);
        used -= start;
    }
}

#[cfg(windows)]
mod net {
    use super::*;
    use std::{ffi::c_void, io, ptr};
    type Handle = *mut c_void;
    #[link(name = "wininet")]
    extern "system" {
        fn InternetOpenW(
            agent: *const u16,
            access: u32,
            proxy: *const u16,
            bypass: *const u16,
            flags: u32,
        ) -> Handle;
        fn InternetOpenUrlW(
            session: Handle,
            url: *const u16,
            headers: *const u16,
            len: u32,
            flags: u32,
            context: usize,
        ) -> Handle;
        fn InternetReadFile(request: Handle, data: *mut u8, len: u32, read: *mut u32) -> i32;
        fn HttpQueryInfoA(
            request: Handle,
            query: u32,
            data: *mut u8,
            len: *mut u32,
            index: *mut u32,
        ) -> i32;
        fn InternetCloseHandle(object: Handle) -> i32;
        fn InternetSetOptionW(handle: Handle, option: u32, value: *const u32, len: u32) -> i32;
    }
    struct Stream(Handle);
    impl Drop for Stream {
        fn drop(&mut self) {
            unsafe {
                InternetCloseHandle(self.0);
            }
        }
    }
    impl Read for Stream {
        fn read(&mut self, data: &mut [u8]) -> io::Result<usize> {
            let mut n = 0;
            if unsafe { InternetReadFile(self.0, data.as_mut_ptr(), data.len() as u32, &mut n) }
                == 0
            {
                Err(io::Error::last_os_error())
            } else {
                Ok(n as usize)
            }
        }
    }

    fn header(request: Handle, key: &str) -> String {
        // HTTP_QUERY_CUSTOM uses the same buffer for the name and response.
        let mut buf = [0u8; 1024];
        buf[..key.len()].copy_from_slice(key.as_bytes());
        let mut len = buf.len() as u32;
        if unsafe { HttpQueryInfoA(request, 65535, buf.as_mut_ptr(), &mut len, ptr::null_mut()) }
            == 0
        {
            return String::new();
        }
        String::from_utf8_lossy(&buf[..len as usize])
            .trim()
            .replace('|', " ")
    }

    pub(super) fn play(
        url: &str,
        tx: &SyncSender<Block>,
        offset: &mut u64,
        publish: &impl Fn(&str),
    ) {
        let agent: Vec<_> = "Map2Lap/1.0\0".encode_utf16().collect();
        let wide: Vec<_> = url.encode_utf16().chain([0]).collect();
        let session = unsafe { InternetOpenW(agent.as_ptr(), 0, ptr::null(), ptr::null(), 0) };
        if session.is_null() {
            return;
        }
        let session = Stream(session);
        // WinINet connect and receive timeouts. A dead station must be retried.
        for option in [2, 6] {
            unsafe {
                InternetSetOptionW(session.0, option, &10000, 4);
            }
        }
        // Reload, no disk cache, cookies, authentication or UI.
        let flags = 0x80000000 | 0x04000000 | 0x00080000 | 0x00040000 | 0x00000200;
        let headers: Vec<_> = "Icy-MetaData: 1\r\n".encode_utf16().collect();
        let request = unsafe {
            InternetOpenUrlW(
                session.0,
                wide.as_ptr(),
                headers.as_ptr(),
                headers.len() as u32,
                flags,
                0,
            )
        };
        if !request.is_null() {
            let interval = header(request, "icy-metaint").parse().unwrap_or(0);
            let name = header(request, "icy-name");
            let bitrate = header(request, "icy-br");
            let prefix = format!("{bitrate}|{name}|");
            publish(&prefix);
            let audio = Icy::new(Stream(request), interval, |meta| {
                publish(&format!("{prefix}{meta}"))
            });
            decode_mp3(audio, tx, offset)
        }
    }
}

#[cfg(windows)]
pub(super) fn producer(url: String, publish: impl Fn(&str) + Send + 'static) -> Receiver<Block> {
    let (tx, rx) = mpsc::sync_channel(12);
    thread::spawn(move || {
        let mut offset = 0;
        loop {
            net::play(&url, &tx, &mut offset, &publish);
            publish("");
            thread::sleep(std::time::Duration::from_secs(2));
        }
    });
    rx
}
