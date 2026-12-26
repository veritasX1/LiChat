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
    let packet = pack(link)?;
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

pub struct Listener {
    instance: c_int,
    /// ggwave 0.4.2 loses its place when given less than a whole frame (1024 samples): the rest waits here.
    rest: Vec<u8>,
}

const FRAME: usize = 1024 * 2;

impl Listener {
    /// None: ggwave's few places are taken.
    pub fn new() -> Option<Self> {
        Some(Self { instance: instance(RX)?, rest: Vec::new() })
    }

    pub fn hear(&mut self, pcm: &[u8]) -> Option<Link> {
        let mut heard = None;
        self.rest.extend_from_slice(pcm);
        let whole = self.rest.len() / FRAME * FRAME;
        for part in self.rest[..whole].chunks(FRAME) {
            let mut packet = [0u8; 256];
            // SAFETY: both buffers are ours and passed with their lengths.
            let size = unsafe { ggwave_ndecode(self.instance, part.as_ptr().cast(), part.len() as c_int, packet.as_mut_ptr().cast(), 256) };
            if let Ok(size @ 1..=256) = usize::try_from(size) {
                heard = heard.or(unpack(&packet[..size]));
            }
        }
        self.rest.drain(..whole);
        heard
    }
}

impl Drop for Listener {
    fn drop(&mut self) {
        free(self.instance);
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
