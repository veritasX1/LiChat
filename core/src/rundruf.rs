//! „Rundruf“ (card 9794eef5): a short text to everybody nearby who listens. Not encrypted, nothing in it says who sends – no
//! account, no name, no key. What comes in proves nothing and is shown as such; it never touches the conversations' groups.
//!
//! Packet, the same by sound and by Bluetooth: version and kind (1 byte) · a random number (4), so that the same call heard twice
//! is shown once · the text (UTF-8) · checksum (3).

use sha2::{Digest, Sha256};

/// Kind 4 beside those of ton.rs: each of the two leaves the other's packets alone.
const HEAD: u8 = 1 << 4 | 4;
const MOST: usize = 140;
/// Bytes of text in one packet.
pub const TEXT: usize = MOST - 1 - 4 - 3;
/// Calls a minute, all senders together – nobody can tell them apart. More are left out.
const A_MINUTE: usize = 10;
const MINUTE: u64 = 60_000;
const REMEMBERED: usize = 200;

fn checksum(body: &[u8]) -> [u8; 3] {
    let digest = Sha256::new().chain_update(b"LiChat-Rundruf-1").chain_update(body).finalize();
    [digest[0], digest[1], digest[2]]
}

/// One line of plain text: no line breaks, nothing invisible that turns the reading direction or hides something.
pub fn clean(text: &str) -> String {
    let hidden = |c: char| matches!(c, '\u{200b}' | '\u{200e}' | '\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2060}'..='\u{206f}' | '\u{feff}' | '\u{fff9}'..='\u{fffb}' | '\u{e0000}'..='\u{e007f}' | '\u{61c}');
    let shown: String = text.chars().map(|c| if c.is_whitespace() { ' ' } else { c }).filter(|c| !c.is_control() && !hidden(*c)).collect();
    shown.split(' ').filter(|w| !w.is_empty()).collect::<Vec<_>>().join(" ")
}

/// None: nothing to say, or too long.
pub fn pack(text: &str, number: u32) -> Option<Vec<u8>> {
    let text = clean(text);
    if text.is_empty() || text.len() > TEXT {
        return None;
    }
    let mut body = vec![HEAD];
    body.extend_from_slice(&number.to_be_bytes());
    body.extend_from_slice(text.as_bytes());
    body.extend_from_slice(&checksum(&body));
    Some(body)
}

/// None for anything that is not exactly one of ours.
pub fn unpack(packet: &[u8]) -> Option<(u32, String)> {
    let (body, sum) = packet.split_at_checked(packet.len().checked_sub(3)?)?;
    if packet.len() > MOST || sum != checksum(body) {
        return None;
    }
    let (&[HEAD, a, b, c, d], text) = body.split_first_chunk::<5>()? else { return None };
    let text = clean(std::str::from_utf8(text).ok()?);
    (!text.is_empty()).then_some((u32::from_be_bytes([a, b, c, d]), text))
}

/// What came in, each call once and not too many.
#[derive(Default)]
pub struct Gate {
    known: std::collections::VecDeque<u32>,
    shown: std::collections::VecDeque<u64>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Taken {
    Call(String),
    /// Too many in this minute.
    Flood,
}

impl Gate {
    /// A call of my own: not to be shown when it comes back.
    pub fn mine(&mut self, packet: &[u8]) {
        if let Some((number, _)) = unpack(packet) {
            self.remember(number);
        }
    }

    /// Read already, oldest first – for the next one, when the bar is closed and opened again: a call goes on for half a minute.
    pub fn numbers(&self) -> Vec<u32> {
        self.known.iter().copied().collect()
    }

    pub fn knows(&mut self, numbers: &[u32]) {
        numbers.iter().for_each(|n| self.remember(*n));
    }

    fn remember(&mut self, number: u32) {
        self.known.push_back(number);
        while self.known.len() > REMEMBERED {
            self.known.pop_front();
        }
    }

    /// None: not one of ours, or known already. [at]: milliseconds of any clock that only goes forward.
    pub fn take(&mut self, packet: &[u8], at: u64) -> Option<Taken> {
        let (number, text) = unpack(packet)?;
        if self.known.contains(&number) {
            return None;
        }
        while self.shown.front().is_some_and(|t| t + MINUTE <= at) {
            self.shown.pop_front();
        }
        // Not remembered: a call that is repeated gets its chance when it is quieter.
        if self.shown.len() >= A_MINUTE {
            return Some(Taken::Flood);
        }
        self.remember(number);
        self.shown.push_back(at);
        Some(Taken::Call(text))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn opened_again() {
        let (mut first, mut second) = (Gate::default(), Gate::default());
        let packet = pack("Hallo", 7).unwrap();
        assert!(first.take(&packet, 0).is_some());
        second.knows(&first.numbers());
        assert_eq!(second.take(&packet, 0), None);
        assert!(second.take(&pack("Hallo", 8).unwrap(), 0).is_some());
    }

    #[test]
    fn there_and_back() {
        for text in ["Hallo", "Grüße 🙂 an alle", &"ä".repeat(TEXT / 2)] {
            let packet = pack(text, 7).unwrap();
            assert!(packet.len() <= MOST);
            assert_eq!(unpack(&packet), Some((7, text.to_string())));
            for i in 0..packet.len() {
                let mut bent = packet.clone();
                bent[i] ^= 4;
                assert_eq!(unpack(&bent), None);
                assert_eq!(unpack(&packet[..i]), None);
            }
        }
        assert_eq!(pack(&"x".repeat(TEXT + 1), 1), None);
        assert_eq!(pack(" \n\u{202e} ", 1), None);
    }

    #[test]
    fn only_what_can_be_seen() {
        assert_eq!(clean("  Treffen\num \u{202e}acht\u{0}\u{7}  Uhr\t👨‍👩‍👧 "), "Treffen um acht Uhr 👨‍👩‍👧");
        // a stranger's packet is cleaned here as well
        let mut body = vec![HEAD, 0, 0, 0, 1];
        body.extend_from_slice("a\u{202e}b\nc".as_bytes());
        body.extend_from_slice(&checksum(&body));
        assert_eq!(unpack(&body), Some((1, "ab c".into())));
    }

    #[test]
    fn once_and_not_too_many() {
        let mut gate = Gate::default();
        let call = |n: u32| pack(&format!("Ruf {n}"), n).unwrap();
        gate.mine(&call(0));
        assert_eq!(gate.take(&call(0), 0), None);
        for n in 1..=A_MINUTE as u32 {
            assert_eq!(gate.take(&call(n), n as u64), Some(Taken::Call(format!("Ruf {n}"))));
            assert_eq!(gate.take(&call(n), n as u64), None);
        }
        assert_eq!(gate.take(&call(99), 100), Some(Taken::Flood));
        assert_eq!(gate.take(&call(99), MINUTE + 100), Some(Taken::Call("Ruf 99".into())));
        assert_eq!(gate.take(b"etwas anderes", 0), None);
    }

    #[cfg(feature = "ton")]
    #[test]
    fn heard_as_sound_and_not_taken_for_a_link() {
        let packet = pack("Wer kommt mit?", 5).unwrap();
        let mut pcm = crate::ton::tones(&packet).unwrap();
        pcm.extend(vec![0; 96000]);
        let mut ear = crate::ton::Listener::new().unwrap();
        let heard: Vec<_> = pcm.chunks(9600).flat_map(|p| ear.packets(p)).collect();
        assert_eq!(heard, vec![packet.clone()]);
        assert_eq!(crate::ton::unpack(&packet), None);
    }
}
