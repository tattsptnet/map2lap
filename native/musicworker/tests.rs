use super::*;

#[test]
fn csp_wraps_on_a_whole_stereo_frame() {
    let mut ring = Ring::default();
    assert_eq!(std::mem::size_of::<Ring>(), 245824);
    assert_eq!(ring.header[..5], [48000, 2, 5, 1920, 7680]);
    ring.write(&[[0.0, 0.0]; CAPACITY - 1]);
    ring.write(&[[0.2, 0.3], [0.4, 0.5]]);
    assert_eq!(ring.samples[CAPACITY - 1], [0.2, 0.3]);
    assert_eq!(ring.samples[0], [0.4, 0.5]);
    assert_eq!(ring.bytes.load(Ordering::Acquire), 245768);
}

#[test]
fn sample_rate_and_channel_changes_keep_wall_time() {
    for rate in [22050, 44100, 48000] {
        let mut converter = Converter::new(rate);
        let mut frames = vec![];
        for _ in 0..rate {
            converter.push([0.3, 0.7], |frame| frames.push(frame));
        }
        assert_eq!(frames.len(), 48000);
        assert!(frames.iter().all(|f| *f == [0.3, 0.7]));
    }
}

#[test]
fn one_stream_has_no_gap_between_recordings() {
    let mut player = Player::new();
    let (tx, rx) = std::sync::mpsc::sync_channel(2);
    for song in 0..2 {
        tx.send(Block {
            song,
            upcoming: 1 - song,
            offset: 0,
            samples: vec![[song as f32, 1.0]; 300],
        })
        .unwrap();
    }
    let mut frames = [[0.0; 2]; 480];
    player.fill(&rx, &mut frames);
    assert_eq!(frames[299], [0.0, 1.0]);
    assert_eq!(frames[300], [1.0, 1.0]);
    assert_eq!(player.song, 1);
    assert_eq!(player.offset, 180);
}

#[test]
fn live_levels_follow_pcm_without_song_metadata() {
    fn tone(hz: f32, gain: f32) -> (f32, f32) {
        let mut meter = Meter::default();
        for i in 0..RATE {
            let wave = gain * (std::f32::consts::TAU * hz * i as f32 / RATE as f32).sin();
            meter.push([wave, -wave]);
        }
        meter.levels()
    }
    assert_eq!(tone(0., 0.), (0., 0.));
    let low = tone(60., 0.3);
    let high = tone(2000., 0.3);
    assert!(low.0 > tone(60., 0.05).0);
    assert!(low.1 > high.1 + 0.5);
    assert!((low.0 - high.0).abs() < 0.02);
}

#[test]
fn radio_decodes_complete_stereo_frames_and_stops_at_eof() {
    // A silent MPEG-1 Layer III frame at 128 kbps, 44.1 kHz.
    let mut silent = vec![0u8; 417];
    silent[..4].copy_from_slice(&[0xff, 0xfb, 0x90, 0]);
    let input = silent.repeat(36);
    let (tx, rx) = mpsc::sync_channel(16);
    let mut offset = 0;
    radio::decode_mp3(&input[..], &tx, &mut offset);
    drop(tx);
    let blocks: Vec<_> = rx.iter().collect();
    assert!(blocks.len() >= 8);
    assert_eq!(offset, (blocks.len() * BLOCK) as u64);
    for (i, b) in blocks.iter().enumerate() {
        assert_eq!(b.offset, (i * BLOCK) as u64);
        assert!(b.samples.iter().all(|f| *f == [0., 0.]));
    }
}

#[test]
fn station_headers_and_icy_updates_never_reach_the_decoder() {
    let mut bytes = "abc\x02StreamTitle='Tiësto - Live';".as_bytes().to_vec();
    bytes.resize(36, 0);
    bytes.extend_from_slice(b"def\0ghi\x01StreamTitle='';\0jkl\0");
    let mut updates = Vec::new();
    let mut audio = Vec::new();
    std::io::Read::read_to_end(
        &mut radio::Icy::new(&bytes[..], 3, |s| updates.push(s)),
        &mut audio,
    )
    .unwrap();
    assert_eq!(audio, b"abcdefghijkl");
    assert_eq!(updates, ["StreamTitle='Tiësto - Live';", "StreamTitle='';"]);
}

#[test]
fn radio_analysis_receives_only_decoded_pcm_over_authenticated_loopback() {
    use std::io::{Read, Write};
    use std::net::TcpStream;
    use std::time::Duration;
    let (mut tap, port) = radio::analysis("0123456789abcdef").unwrap();
    let mut wrong = TcpStream::connect(("127.0.0.1", port)).unwrap();
    wrong
        .set_read_timeout(Some(Duration::from_secs(2)))
        .unwrap();
    wrong.write_all(b"0000000000000000").unwrap();
    assert_eq!(wrong.read(&mut [0]).unwrap(), 0);
    let mut client = TcpStream::connect(("127.0.0.1", port)).unwrap();
    client
        .set_read_timeout(Some(Duration::from_secs(2)))
        .unwrap();
    client.write_all(b"0123456789abcdef").unwrap();
    let mut ack = [0];
    client.read_exact(&mut ack).unwrap();
    assert_eq!(ack, [1]);
    tap.push(&vec![[1., 0.]; BLOCK / 2]);
    tap.push(&vec![[0., -1.]; BLOCK / 2]);
    let mut data = vec![0; BLOCK * 2];
    client.read_exact(&mut data).unwrap();
    assert_eq!(i16::from_le_bytes([data[0], data[1]]), 16384);
    assert_eq!(i16::from_le_bytes([data[BLOCK], data[BLOCK + 1]]), -16384);
}
