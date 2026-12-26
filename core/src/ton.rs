//! „Koppeln per Ton“ (card 327fac86): the links of the QR codes as audible sound, through ggwave. Nothing is recorded; the
//! microphone's samples only run through here. Everybody in the room hears it and could play something else – so what is
//! heard is never trusted: the apps show it and ask, contacts do not count as verified.
//!
//! Packet: version and kind (1 byte) · length of the server's address (1) · address without https:// · then
//!   invitation, device: the code (ASCII without dashes) · contact: fingerprint (16) and user name · checksum (3).
//! The address is always there: one name may exist on several servers.

use std::ffi::{c_int, c_void};
use std::sync::Mutex;

use sha2::{Digest, Sha256};

pub const INVITATION: u8 = 1;
pub const CONTACT: u8 = 2;
pub const DEVICE: u8 = 3;

const VERSION: u8 = 1;
const MOST: usize = 140; // ggwave's longest payload
const RATE: f32 = 48000.0;
const AUDIBLE_FAST: c_int = 1; // Michelle's measurement 26.12.: heard both ways, about 15 bytes per second
const VOLUME: c_int = 25;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Link {
    pub art: u8,
    /// with https:// (http:// only for tests on this computer)
    pub server: String,
    /// the code, or a contact's user name
    pub text: String,
    /// a contact's fingerprint (16 bytes), else empty
    pub fp: Vec<u8>,
}

fn checksum(body: &[u8]) -> [u8; 3] {
    let digest = Sha256::new().chain_update(b"LiChat-Ton-1").chain_update(body).finalize();
    [digest[0], digest[1], digest[2]]
}

fn host_ok(host: &str) -> bool {
    !host.is_empty() && host.bytes().all(|b| b.is_ascii_alphanumeric() || b"-.:/[]_".contains(&b))
}

fn text_ok(art: u8, text: &str) -> bool {
    match art {
        INVITATION | DEVICE => (4..=40).contains(&text.len()) && text.bytes().all(|b| b.is_ascii_uppercase() || b.is_ascii_digit()),
        CONTACT => (2..=32).contains(&text.len()) && text.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b"._-".contains(&b)),
        _ => false,
    }
}

pub fn pack(link: &Link) -> Option<Vec<u8>> {
    let (host, plain) = match (link.server.strip_prefix("https://"), link.server.strip_prefix("http://")) {
        (Some(host), _) => (host, 0),
        (_, Some(host)) => (host, 8),
        _ => return None,
    };
    let host = host.trim_end_matches('/');
    let text = if link.art == CONTACT { link.text.clone() } else { link.text.replace('-', "").to_uppercase() };
    if !host_ok(host) || !text_ok(link.art, &text) || link.fp.len() != if link.art == CONTACT { 16 } else { 0 } {
        return None;
    }
    let mut body = vec![VERSION << 4 | plain | link.art, u8::try_from(host.len()).ok()?];
    body.extend_from_slice(host.as_bytes());
    body.extend_from_slice(&link.fp);
    body.extend_from_slice(text.as_bytes());
    body.extend_from_slice(&checksum(&body));
    (body.len() <= MOST).then_some(body)
}

/// None for anything that is not exactly one of ours – other ggwave sounds, a newer version, a broken packet.
pub fn unpack(packet: &[u8]) -> Option<Link> {
    let (body, sum) = packet.split_at_checked(packet.len().checked_sub(3)?)?;
    if sum != checksum(body) {
        return None;
    }
    let (&[head, length], rest) = body.split_first_chunk::<2>()?;
    if head >> 4 != VERSION {
        return None;
    }
    let art = head & 7;
    let (host, rest) = rest.split_at_checked(length as usize)?;
    let (fp, text) = rest.split_at_checked(if art == CONTACT { 16 } else { 0 })?;
    let (host, text) = (std::str::from_utf8(host).ok()?, std::str::from_utf8(text).ok()?);
    if !host_ok(host) || !text_ok(art, text) {
        return None;
    }
    let server = format!("{}{host}", if head & 8 == 0 { "https://" } else { "http://" });
    Some(Link { art, server, text: text.into(), fp: fp.into() })
}

// ggwave.h, its C interface -------------------------------------------------------------------------------------------

#[repr(C)]
#[derive(Clone, Copy)]
struct Parameters {
    payload_length: c_int,
    sample_rate_inp: f32,
    sample_rate_out: f32,
    sample_rate: f32,
    samples_per_frame: c_int,
    sound_marker_threshold: f32,
    sample_format_inp: c_int,
    sample_format_out: c_int,
    operating_mode: c_int,
}

const I16: c_int = 4;
const RX: c_int = 1 << 1;
const TX: c_int = 1 << 2;

unsafe extern "C" {
    fn ggwave_setLogFile(file: *mut c_void);
    fn ggwave_getDefaultParameters() -> Parameters;
    fn ggwave_init(parameters: Parameters) -> c_int;
    fn ggwave_free(instance: c_int);
    fn ggwave_encode(instance: c_int, payload: *const c_void, size: c_int, protocol: c_int, volume: c_int, out: *mut c_void, query: c_int) -> c_int;
    fn ggwave_ndecode(instance: c_int, sound: *const c_void, size: c_int, payload: *mut c_void, most: c_int) -> c_int;
    fn ggwave_rxToggleProtocol(protocol: c_int, on: c_int);
    fn lichat_ton_laeuft(instance: c_int) -> c_int; // ton.cpp
    fn lichat_ton_zeichen(instance: c_int) -> c_int;
}

/// ggwave keeps its instances in a plain global list.
static MAKING: Mutex<()> = Mutex::new(());

fn instance(mode: c_int) -> Option<c_int> {
    let _one = MAKING.lock().unwrap_or_else(|e| e.into_inner());
    // SAFETY: the list of instances is only touched under MAKING; the parameters are ggwave's own with a format it knows.
    unsafe {
        ggwave_setLogFile(std::ptr::null_mut());
        for protocol in 0..22 {
            ggwave_rxToggleProtocol(protocol, (protocol == AUDIBLE_FAST) as c_int); // only ours: fewer mishearings
        }
        let mut p = ggwave_getDefaultParameters();
        (p.sample_rate_inp, p.sample_rate_out) = (RATE, RATE);
        (p.sample_format_inp, p.sample_format_out, p.operating_mode) = (I16, I16, mode);
        p.sound_marker_threshold = 1.7; // ggwave: 3 – too strict for a room (measured by Michelle, f0e9923d)
        let made = ggwave_init(p);
        (made >= 0).then_some(made)
    }
}

fn free(instance: c_int) {
    let _one = MAKING.lock().unwrap_or_else(|e| e.into_inner());
    // SAFETY: called once for an instance made above.
    unsafe { ggwave_free(instance) }
}

/// The link as sound: 16 bit mono at 48 kHz (little endian).
pub fn sound(link: &Link) -> Option<Vec<u8>> {
    tones(&pack(link)?)
}

/// Any packet of up to 140 bytes as sound (also koppler.rs).
pub fn tones(packet: &[u8]) -> Option<Vec<u8>> {
    if packet.len() > MOST {
        return None;
    }
    let made = instance(TX)?;
    let (data, size) = (packet.as_ptr().cast(), packet.len() as c_int);
    // SAFETY: [out] is as long as ggwave says it needs for this packet.
    let out = unsafe {
        let need = ggwave_encode(made, data, size, AUDIBLE_FAST, VOLUME, std::ptr::null_mut(), 1);
        let mut out = vec![0u8; usize::try_from(need).unwrap_or(0)];
        let wrote = if out.is_empty() { 0 } else { ggwave_encode(made, data, size, AUDIBLE_FAST, VOLUME, out.as_mut_ptr().cast(), 0) };
        out.truncate(usize::try_from(wrote).unwrap_or(0));
        out
    };
    free(made);
    (!out.is_empty()).then_some(out)
}

/// One ggwave receiver. It hears only what falls well into its raster of 1024 samples, hence two of them, half a frame apart.
struct Ear {
    instance: c_int,
    /// Bytes to leave out at the start of a piece: 0 or half a frame.
    shift: usize,
    /// Frames since ggwave took something for the opening of a sound.
    since: u32,
    /// The opening sign did not last: probably speech. ggwave would stay deaf for up to 26 seconds, so a fresh ear took over;
    /// this one goes on in case it was a sound after all.
    doubtful: bool,
}

impl Ear {
    fn new(shift: usize) -> Option<Self> {
        Some(Self { instance: instance(RX)?, shift, since: 0, doubtful: false })
    }
}

impl Drop for Ear {
    fn drop(&mut self) {
        free(self.instance);
    }
}

pub struct Listener {
    ears: Vec<Ear>,
    /// ggwave 0.4.2 loses its place when given less than a whole frame (1024 samples): the rest waits here.
    rest: Vec<u8>,
    /// Frames so far, and what was heard last: both ears hear the same sound.
    frames: u64,
    last: Vec<(u64, Vec<u8>)>,
}

const FRAME: usize = 1024 * 2;
const SURE: u32 = 8; // the opening sign lasts 16 frames; the spectrum is the mean of the last 4
const DOUBTFUL: usize = 6;
const SAME: u64 = 47; // a second: no sound is that short

impl Listener {
    /// None: ggwave's places are taken.
    pub fn new() -> Option<Self> {
        Some(Self { ears: vec![Ear::new(0)?, Ear::new(FRAME / 2)?], rest: Vec::new(), frames: 0, last: Vec::new() })
    }

    pub fn hear(&mut self, pcm: &[u8]) -> Option<Link> {
        self.packets(pcm).iter().find_map(|p| unpack(p))
    }

    /// A sound has begun and is not over: its opening sign was heard and lasted.
    pub fn receiving(&self) -> bool {
        self.ears.iter().any(|e| !e.doubtful && e.since >= SURE)
    }

    /// Whatever ggwave made out in it, unchecked.
    pub fn packets(&mut self, pcm: &[u8]) -> Vec<Vec<u8>> {
        let mut heard = Vec::new();
        self.rest.extend_from_slice(pcm);
        let mut at = 0;
        while self.rest.len() >= at + FRAME + FRAME / 2 {
            self.frames += 1;
            let mut fresh = Vec::new();
            for ear in &mut self.ears {
                let part = &self.rest[at + ear.shift..][..FRAME];
                let mut packet = [0u8; 256];
                // SAFETY: both buffers are ours and passed with their lengths; the instance is this ear's own.
                let (size, on) = unsafe {
                    (ggwave_ndecode(ear.instance, part.as_ptr().cast(), FRAME as c_int, packet.as_mut_ptr().cast(), 256), lichat_ton_laeuft(ear.instance) != 0)
                };
                ear.since = if on { ear.since + 1 } else { 0 };
                // SAFETY: only reads, as above.
                if ear.since == SURE && !ear.doubtful && unsafe { lichat_ton_zeichen(ear.instance) } < 15 {
                    ear.doubtful = true;
                    fresh.extend(Ear::new(ear.shift));
                }
                if let Ok(size @ 1..=256) = usize::try_from(size) {
                    let packet = packet[..size].to_vec();
                    self.last.retain(|(when, _)| self.frames - when < SAME);
                    if !self.last.iter().any(|(_, p)| *p == packet) {
                        self.last.push((self.frames, packet.clone()));
                        heard.push(packet);
                    }
                }
            }
            self.ears.retain(|e| !e.doubtful || e.since > 0);
            self.ears.append(&mut fresh);
            if self.ears.iter().filter(|e| e.doubtful).count() > DOUBTFUL {
                let oldest = self.ears.iter().position(|e| e.doubtful).unwrap_or(0);
                self.ears.remove(oldest);
            }
            at += FRAME;
        }
        self.rest.drain(..at);
        heard
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn examples() -> Vec<Link> {
        let link = |art, server: &str, text: &str, fp: &[u8]| Link { art, server: server.into(), text: text.into(), fp: fp.into() };
        vec![
            link(INVITATION, "https://chat.example.org", "K7QXABCDEFGHJKMN", &[]),
            link(CONTACT, "https://chat.example.org", "erika.mustermann", &[7; 16]),
            link(DEVICE, "http://127.0.0.1:8440", "AB2CDE3F", &[]),
        ]
    }

    /// A small generator, the same numbers every time.
    fn noise(seed: &mut u64) -> i32 {
        *seed ^= *seed << 13;
        *seed ^= *seed >> 7;
        *seed ^= *seed << 17;
        (*seed % 2001) as i32 - 1000
    }

    fn mixed(pcm: &[u8], gain: f32, hiss: i32, seed: &mut u64) -> Vec<u8> {
        pcm.chunks(2).flat_map(|s| ((i16::from_le_bytes([s[0], s[1]]) as f32 * gain) as i32 + noise(seed) * hiss / 1000).clamp(-32768, 32767).to_le_bytes()[..2].to_vec()).collect()
    }

    #[test]
    fn heard_as_sent() {
        let mut seed = 42;
        for link in examples() {
            let pcm = sound(&link).unwrap();
            let seconds = pcm.len() as f32 / 96000.0;
            assert!((1.0..9.0).contains(&seconds), "{seconds}");
            for (gain, hiss) in [(1.0, 0), (0.05, 100), (1.0, 3000)] {
                let mut room = mixed(&vec![0; 48000], 1.0, hiss, &mut seed);
                room.extend(mixed(&pcm, gain, hiss, &mut seed));
                room.extend(mixed(&vec![0; 96000], 1.0, hiss, &mut seed));
                for piece in [960, 7000] {
                    let mut listener = Listener::new().unwrap();
                    let heard: Vec<Link> = room.chunks(piece).filter_map(|p| listener.hear(p)).collect();
                    assert_eq!(heard, vec![link.clone()], "Lautstärke {gain}, Rauschen {hiss}, Stücke {piece}");
                }
            }
        }
    }

    #[test]
    fn packets_only_exactly_ours() {
        for link in examples() {
            let packet = pack(&link).unwrap();
            assert_eq!(unpack(&packet), Some(link));
            for i in 0..packet.len() {
                let mut bent = packet.clone();
                bent[i] ^= 1;
                assert_eq!(unpack(&bent), None);
                assert_eq!(unpack(&packet[..i]), None);
            }
        }
        let bad = |art, server: &str, text: &str, fp: Vec<u8>| assert_eq!(pack(&Link { art, server: server.into(), text: text.into(), fp }), None);
        bad(DEVICE, "ftp://x", "AB2CDE3F", vec![]);
        bad(DEVICE, "https://x y", "AB2CDE3F", vec![]);
        bad(DEVICE, "https://x\u{202e}y", "AB2CDE3F", vec![]);
        bad(CONTACT, "https://x", "Erika\n", vec![0; 16]);
        bad(CONTACT, "https://x", "erika", vec![]);
        bad(9, "https://x", "AB2CDE3F", vec![]);
        bad(DEVICE, &format!("https://{}", "x".repeat(130)), "AB2CDE3F", vec![]);
        // with a right checksum, but nonsense inside
        for body in [&[0x13, 200, b'x'][..], &[0x23, 1, b'x', b'A', b'B', b'2', b'C'], &[0x13, 1, 0xff, b'A', b'B', b'2', b'C'], &[], &[0x12]] {
            let mut packet = body.to_vec();
            packet.extend(checksum(body));
            assert_eq!(unpack(&packet), None);
        }
    }

    /// Whatever the room plays: no crash, nothing heard. Bent and cut sounds of ours too.
    #[test]
    fn says_when_a_sound_begins_and_ends() {
        let pcm = [vec![0u8; 48000], tones(&[7u8; 140]).unwrap(), vec![0u8; 96000]].concat();
        let mut ear = Listener::new().unwrap();
        let (mut began, mut ended, mut at) = (None, None, 0);
        for piece in pcm.chunks(9600) {
            let got = !ear.packets(piece).is_empty();
            at += piece.len();
            if ear.receiving() && began.is_none() { began = Some(at); }
            if got { ended = Some(at); assert!(!ear.receiving()); }
        }
        assert!(began.unwrap() < 48000 + 96000, "in der ersten Sekunde des Tons: {began:?}");
        assert!(ended.unwrap() > began.unwrap() + 96000);
        assert!(!ear.receiving());
    }

    /// Speech can look like the opening of a sound; ggwave then heard nothing else for 26 seconds (measured 26.12.).
    #[test]
    fn a_false_start_does_not_make_deaf() {
        let whole = tones(&[7u8; 100]).unwrap();
        let mut ear = Listener::new().unwrap();
        let (mut sure, mut seed) = (false, 7);
        for _ in 0..9 {
            let hiss = mixed(&vec![0u8; 48000], 1.0, 200, &mut seed);
            for piece in [&whole[..FRAME * 4], &hiss[..]].concat().chunks(4800) {
                assert!(ear.packets(piece).is_empty());
                sure |= ear.receiving();
            }
        }
        assert!(!sure, "der abgebrochene Anfang gilt nicht als Ton");
        assert!(ear.ears.iter().any(|e| e.doubtful), "sonst prüft das hier nichts");
        assert!(ear.ears.len() <= 2 + DOUBTFUL);
        assert_eq!(ear.packets(&[&whole[..], &vec![0u8; 96000]].concat()), vec![vec![7u8; 100]], "genau einmal");
    }

    #[test]
    #[ignore = "Messung: TONPROBE=mitschnitt.wav, TONSPRACHE=a.wav:b.wav (48 kHz mono)"]
    fn measure() {
        let read = |p: &str| std::fs::read(p).unwrap()[44..].to_vec();
        if let Ok(probe) = std::env::var("TONPROBE") {
            let (x, mut found) = (read(&probe), 0);
            for t in [3.6, 34.5, 17.2, 25.7, 48.2] {
                for k in 0..32 {
                    let at = (t * 48000.0) as usize * 2 + k * 64;
                    let mut ear = Listener::new().unwrap();
                    found += (ear.packets(&x[at..at + 4 * 96000 + 19200]).len() == 1) as u32;
                }
            }
            println!("Antworten: {found}/160");
        }
        for p in std::env::var("TONSPRACHE").unwrap_or_default().split(':').filter(|p| !p.is_empty()) {
            let (mut ear, mut on, mut starts, mut most, mut was) = (Listener::new().unwrap(), 0, 0, 0, false);
            for piece in read(p).chunks(9600) {
                ear.packets(piece);
                let now = ear.receiving();
                (on, starts, most, was) = (on + now as u32, starts + (now && !was) as u32, most.max(ear.ears.len()), now);
            }
            println!("{p}: {starts} falsche Anfänge, {} s, höchstens {most} Ohren", on as f32 / 10.0);
        }
    }

    #[test]
    fn noise_says_nothing() {
        let mut seed = 7;
        let mut listener = Listener::new().unwrap();
        for loud in [100, 3000, 30000] {
            assert_eq!(listener.hear(&mixed(&vec![0; 96000 * 10], 1.0, loud, &mut seed)), None);
        }
        let pcm = sound(&examples()[1]).unwrap();
        for k in 1..12 {
            let cut = pcm.len() / 12 * k & !1;
            assert_eq!(listener.hear(&pcm[cut..]), None);
            assert_eq!(listener.hear(&pcm[..cut]), None);
            assert_eq!(listener.hear(&vec![0; 96000]), None);
        }
        let mut again = Listener::new().unwrap();
        assert_eq!(again.hear(&[1]), None);
    }
}
