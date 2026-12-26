//! „Akustikkoppler“ (card f0e9923d): text messages of an existing conversation as sound, end-to-end encrypted. Everybody
//! in the room hears the tones and can record them or play others.
//!
//! An MLS message is far too big for 140 bytes at 15 bytes per second. So a key comes out of the group ([`Device::sound_key`],
//! the MLS exporter, a new one with every change of the group), and out of that one key per device and counter. What this
//! proves: it came from a device of this conversation. Which one is only claimed. With two people that is enough; in a group
//! (68425a40) every message carries the device's signature, encrypted along with it, and packets have kinds of their own.
//! Answers carry none: a member of the group could answer for another, so the apps only say „Bestätigung gehört“.
//! No forward secrecy inside an epoch: whoever gets the opened state of the phone can read what was recorded during it.
//!
//! A counter is used once: the app stores it before anything sounds. The same packet may sound again (it is the same
//! bytes), a different text never under the same counter – that would break AES-GCM.
//!
//! The packets do not know what carries them (9dc45951): sound, Bluetooth, light. A counter belongs to the packet, not to the
//! carrier – the same bytes may go every way, and whoever hears them twice shows them once.
//!
//! Part: head (version, 1) · epoch (its last byte) · who (1) · counter (2) · number and count (1) · ciphertext, tag (16)
//! Answer: head (version, 2) · epoch · who answers (1) · counter of the first part (2) · which parts are missing (1) · tag

use openmls_rust_crypto::OpenMlsRustCrypto;
use openmls_traits::{crypto::OpenMlsCrypto, types::{AeadType, HashType, SignatureScheme}, OpenMlsProvider};

const PART: u8 = 0x21;
const ANSWER: u8 = 0x22;
const GROUP_PART: u8 = 0x23;
const GROUP_ANSWER: u8 = 0x24;
const HEAD: usize = 6;
/// Ed25519.
pub const SIGNATURE: usize = 64;
const TAG: usize = 16;
/// What one sound carries of the message.
pub const ROOM: usize = 140 - HEAD - TAG;
/// Longer takes minutes; also the bits of an answer.
pub const PARTS: usize = 6;

/// One epoch of a conversation: its key and the signature keys of the devices in it.
#[derive(Clone)]
pub struct Epoch {
    pub epoch: u64,
    pub key: Vec<u8>,
    pub devices: Vec<Vec<u8>>,
    /// More than two people: the conversation. It belongs to the epoch – somebody may not know yet that a third person came.
    pub group: Option<Vec<u8>>,
}

/// What a device signs in a group. Begins unlike anything MLS signs with the same key („MLS 1.0 …“ behind a length).
pub fn signed(conversation: &[u8], epoch: u64, device: &[u8], counter: u16, body: &[u8]) -> Vec<u8> {
    let long = |b: &[u8]| (b.len() as u32).to_be_bytes();
    [b"LiChat Akustikkopplung in Gruppen 1\0", &long(conversation)[..], conversation, &epoch.to_be_bytes(), &long(device), device, &counter.to_be_bytes(), body].concat()
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Heard {
    /// Part of a message: [have] of [count] are here.
    Part { epoch: u64, device: Vec<u8>, counter: u16, have: u8, count: u8, last: bool },
    /// All of it. [counter] is the first part's – the app keeps those it has shown, a recording of it changes nothing.
    Message { epoch: u64, device: Vec<u8>, counter: u16, payload: Vec<u8> },
    /// [device] has it, up to the parts in [missing] (a bit each).
    Answer { epoch: u64, device: Vec<u8>, counter: u16, missing: u8 },
}

struct Half {
    epoch: u64,
    device: Vec<u8>,
    counter: u16,
    parts: Vec<Option<Vec<u8>>>,
}

/// The ear and mouth of one open „Per Ton“ screen.
pub struct Koppler {
    crypto: OpenMlsRustCrypto,
    epochs: Vec<Epoch>,
    me: Vec<u8>,
    halves: Vec<Half>,
}

impl Koppler {
    /// [epochs]: the newest first – the first one is written with, all are read.
    pub fn new(epochs: Vec<Epoch>, me: Vec<u8>) -> Self {
        Self { crypto: OpenMlsRustCrypto::default(), epochs, me, halves: Vec::new() }
    }

    /// The epoch it writes with.
    pub fn epoch(&self) -> Option<u64> {
        self.epochs.first().map(|e| e.epoch)
    }

    fn derive(&self, epoch: &Epoch, what: &[u8], device: &[u8], more: &[u8], length: usize) -> Option<Vec<u8>> {
        let info = [b"lichat koppler\0", what, b"\0", device, more].concat();
        self.crypto.crypto().hkdf_expand(HashType::Sha2_256, &epoch.key, &info, length).ok().map(|s| s.as_slice().to_vec())
    }

    /// One byte that names a device in this epoch, without telling the room which one.
    fn name(&self, epoch: &Epoch, device: &[u8]) -> Option<u8> {
        self.derive(epoch, b"wer", device, &[], 1).map(|b| b[0])
    }

    /// Where the devices of this conversation find each other by radio: one id per epoch for a quarter of an hour ([slot]).
    /// Without the key it is a random number – nobody can tell which conversation it is, or that two of them belong together.
    pub fn meeting(&self, slot: u64) -> Vec<(u64, Vec<u8>)> {
        self.epochs.iter().filter_map(|e| Some((e.epoch, self.derive(e, b"treffpunkt", &[], &slot.to_be_bytes(), 16)?))).collect()
    }

    fn seal(&self, epoch: &Epoch, what: &[u8], device: &[u8], head: &[u8], data: &[u8]) -> Option<Vec<u8>> {
        let secret = self.derive(epoch, what, device, head, 28)?;
        let sealed = self.crypto.crypto().aead_encrypt(AeadType::Aes128Gcm, &secret[..16], data, &secret[16..], head).ok()?;
        Some([head, &sealed].concat())
    }

    fn open(&self, epoch: &Epoch, what: &[u8], device: &[u8], packet: &[u8]) -> Option<Vec<u8>> {
        let (head, sealed) = packet.split_at_checked(HEAD)?;
        let secret = self.derive(epoch, what, device, head, 28)?;
        self.crypto.crypto().aead_decrypt(AeadType::Aes128Gcm, &secret[..16], sealed, &secret[16..], head).ok()
    }

    /// The body of a group's message whose signature holds.
    fn verified(&self, epoch: u64, device: &[u8], counter: u16, mut payload: Vec<u8>) -> Option<Vec<u8>> {
        let Some(group) = &self.epochs.iter().find(|e| e.epoch == epoch)?.group else { return Some(payload) };
        let signature = payload.split_off(payload.len().checked_sub(SIGNATURE)?);
        self.crypto.crypto().verify_signature(SignatureScheme::ED25519, &signed(group, epoch, device, counter, &payload), device, &signature).ok()?;
        Some(payload)
    }

    /// The message as packets, one sound each. It uses up as many counters as there are packets, from [counter] on. In a group
    /// [payload] ends with the signature ([`crate::Device::sound_sign`]) – without a right one nothing goes out.
    pub fn parts(&self, counter: u16, payload: &[u8]) -> Option<Vec<Vec<u8>>> {
        let epoch = self.epochs.first()?;
        self.verified(epoch.epoch, &self.me, counter, payload.to_vec())?;
        let kind = if epoch.group.is_some() { GROUP_PART } else { PART };
        let count = payload.len().div_ceil(ROOM);
        if !(1..=PARTS).contains(&count) || counter as usize + count > u16::MAX as usize {
            return None;
        }
        let name = self.name(epoch, &self.me)?;
        payload.chunks(ROOM).enumerate().map(|(i, piece)| {
            let [high, low] = (counter + i as u16).to_be_bytes();
            self.seal(epoch, b"teil", &self.me, &[kind, epoch.epoch as u8, name, high, low, (i << 4 | count) as u8], piece)
        }).collect()
    }

    /// „I have it“ – or which parts to play again.
    pub fn answer(&self, epoch: u64, device: &[u8], counter: u16, missing: u8) -> Option<Vec<u8>> {
        let epoch = self.epochs.iter().find(|e| e.epoch == epoch)?;
        let kind = if epoch.group.is_some() { GROUP_ANSWER } else { ANSWER };
        let [high, low] = counter.to_be_bytes();
        // bound to the sender: with two people both may be at the same counter
        self.seal(epoch, &[b"antwort", device].concat(), &self.me, &[kind, epoch.epoch as u8, self.name(epoch, &self.me)?, high, low, missing], &[])
    }

    /// Which parts of a begun message are missing (a bit each); None: nothing begun.
    pub fn missing(&self, epoch: u64, device: &[u8], counter: u16) -> Option<u8> {
        let half = self.halves.iter().find(|h| h.epoch == epoch && h.device == device && h.counter == counter)?;
        Some(half.parts.iter().enumerate().filter(|(_, p)| p.is_none()).map(|(i, _)| 1 << i).sum())
    }

    /// None: not for this conversation, forged, broken, from an epoch without a key here, or of this device itself.
    pub fn hear(&mut self, packet: &[u8]) -> Option<Heard> {
        let &[kind, short, name, high, low, more] = packet.first_chunk::<HEAD>()?;
        if packet.len() > 140 || !matches!(kind, PART | ANSWER | GROUP_PART | GROUP_ANSWER) {
            return None;
        }
        let (part, group) = (matches!(kind, PART | GROUP_PART), matches!(kind, GROUP_PART | GROUP_ANSWER));
        let counter = u16::from_be_bytes([high, low]);
        let mut found = None;
        'search: for epoch in self.epochs.iter().filter(|e| e.epoch as u8 == short && e.group.is_some() == group) {
            for device in epoch.devices.iter().filter(|d| **d != self.me) {
                if self.name(epoch, device) != Some(name) {
                    continue;
                }
                let what = if part { b"teil".to_vec() } else { [b"antwort", &self.me[..]].concat() };
                if let Some(data) = self.open(epoch, &what, device, packet) {
                    found = Some((epoch.epoch, device.clone(), data));
                    break 'search;
                }
            }
        }
        let (epoch, device, data) = found?;
        if !part {
            return data.is_empty().then_some(Heard::Answer { epoch, device, counter, missing: more });
        }
        let (i, count) = ((more >> 4) as usize, (more & 15) as usize);
        if count == 0 || count > PARTS || i >= count || data.is_empty() || (i + 1 < count && data.len() != ROOM) {
            return None;
        }
        let counter = counter.checked_sub(i as u16)?;
        let same = |h: &Half| h.epoch == epoch && h.device == device && h.counter == counter && h.parts.len() == count;
        let at = match self.halves.iter().position(same) {
            Some(at) => at,
            None => {
                if self.halves.len() >= 4 {
                    self.halves.remove(0);
                }
                self.halves.push(Half { epoch, device: device.clone(), counter, parts: vec![None; count] });
                self.halves.len() - 1
            }
        };
        self.halves[at].parts[i] = Some(data);
        let have = self.halves[at].parts.iter().flatten().count();
        if have < count {
            return Some(Heard::Part { epoch, device, counter, have: have as u8, count: count as u8, last: i + 1 == count });
        }
        let half = self.halves.remove(at);
        let payload = self.verified(epoch, &device, counter, half.parts.into_iter().flatten().flatten().collect())?;
        Some(Heard::Message { epoch, device, counter, payload })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pair() -> (Koppler, Koppler) {
        let epoch = |n: u64| Epoch { epoch: n, key: vec![n as u8; 32], devices: vec![vec![1; 32], vec![2; 32]], group: None };
        (Koppler::new(vec![epoch(7), epoch(6)], vec![1; 32]), Koppler::new(vec![epoch(8), epoch(7)], vec![2; 32]))
    }

    #[test]
    fn a_long_message_arrives_whole_even_out_of_order() {
        let (max, mut erika) = pair();
        let text = "Grüße, 🙂 bis später! ".repeat(14).into_bytes();
        let parts = max.parts(300, &text).unwrap();
        assert_eq!(parts.len(), text.len().div_ceil(ROOM));
        assert!(parts.iter().all(|p| p.len() <= 140));
        let last = parts.len() - 1;
        assert!(matches!(erika.hear(&parts[last]), Some(Heard::Part { have: 1, last: true, .. })));
        assert_eq!(erika.missing(7, &[1; 32], 300), Some((1 << last) - 1));
        for p in &parts[1..last] {
            erika.hear(p);
        }
        assert_eq!(erika.missing(7, &[1; 32], 300), Some(1));
        assert_eq!(erika.hear(&parts[0]), Some(Heard::Message { epoch: 7, device: vec![1; 32], counter: 300, payload: text }));
        assert_eq!(erika.missing(7, &[1; 32], 300), None);
    }

    #[test]
    fn answers_reach_only_whom_they_mean() {
        let (mut max, mut erika) = pair();
        let answer = erika.answer(7, &[1; 32], 300, 5).unwrap();
        assert_eq!(answer.len(), 22);
        assert_eq!(max.hear(&answer), Some(Heard::Answer { epoch: 7, device: vec![2; 32], counter: 300, missing: 5 }));
        assert_eq!(erika.hear(&answer), None, "die eigene");
        let to_another = erika.answer(7, &[3; 32], 300, 5).unwrap();
        assert_eq!(max.hear(&to_another), None);
    }

    #[test]
    fn nothing_foreign_bent_or_of_my_own() {
        let (mut max, mut erika) = pair();
        let packet = max.parts(1, b"Hallo").unwrap().remove(0);
        assert_eq!(max.hear(&packet), None, "die eigene");
        for i in 0..packet.len() {
            for bit in [1, 16, 128] {
                let mut bent = packet.clone();
                bent[i] ^= bit;
                assert_eq!(erika.hear(&bent), None);
            }
            assert_eq!(erika.hear(&packet[..i]), None);
        }
        let stranger = Koppler::new(vec![Epoch { epoch: 7, key: vec![9; 32], devices: vec![vec![1; 32], vec![2; 32]], group: None }], vec![1; 32]);
        assert_eq!(erika.hear(&stranger.parts(1, b"Hallo").unwrap()[0]), None);
        let newer = Koppler::new(vec![Epoch { epoch: 9, key: vec![9; 32], devices: vec![vec![1; 32]], group: None }], vec![1; 32]);
        assert_eq!(erika.hear(&newer.parts(1, b"Hallo").unwrap()[0]), None, "Epoche ohne Schlüssel");
        assert!(matches!(erika.hear(&packet), Some(Heard::Message { .. })));
        assert_eq!(max.parts(1, b""), None);
        assert_eq!(max.parts(1, &[1; ROOM * PARTS + 1]), None);
        assert_eq!(max.parts(u16::MAX, b"Hallo"), None);
    }

    #[test]
    fn both_meet_at_the_same_place_and_nobody_else_knows_it() {
        let (max, erika) = pair();
        let (a, b) = (max.meeting(100), erika.meeting(100));
        assert_eq!(a.iter().map(|m| m.0).collect::<Vec<_>>(), [7, 6]);
        assert_eq!(a[0], b[1], "dieselbe Epoche, derselbe Ort");
        assert_ne!(a[0].1, a[1].1);
        assert_ne!(a[0].1, max.meeting(101)[0].1, "wechselt");
        let stranger = Koppler::new(vec![Epoch { epoch: 7, key: vec![9; 32], devices: vec![], group: None }], vec![1; 32]);
        assert_ne!(a[0].1, stranger.meeting(100)[0].1);
    }

    /// Three people with real keys, in one epoch.
    fn group() -> (Vec<crate::Device>, Vec<Koppler>) {
        let people: Vec<crate::Device> = ["max", "erika", "moritz"].iter().map(|n| crate::Device::new(n).unwrap()).collect();
        let devices: Vec<Vec<u8>> = people.iter().map(|p| p.identity_key()).collect();
        let ears = devices.iter().map(|me| Koppler::new(vec![Epoch { epoch: 7, key: vec![7; 32], devices: devices.clone(), group: Some(b"gruppe".to_vec()) }], me.clone())).collect();
        (people, ears)
    }

    #[test]
    fn everybody_in_a_group_hears_who_it_was() {
        let (people, mut ears) = group();
        let max = people[0].identity_key();
        for text in ["Hallo", &"Grüße, 🙂 bis später! ".repeat(14)] {
            let body = text.as_bytes();
            let parts = ears[0].parts(9, &people[0].sound_sign(b"gruppe", 7, 9, body).unwrap()).unwrap();
            assert!(parts.iter().all(|p| p.len() <= 140 && p[0] == GROUP_PART));
            for ear in &mut ears[1..] {
                let heard = parts.iter().filter_map(|p| ear.hear(p)).last();
                assert_eq!(heard, Some(Heard::Message { epoch: 7, device: max.clone(), counter: 9, payload: body.to_vec() }));
            }
            assert_eq!(ears[0].parts(9, body), None, "ohne Unterschrift geht nichts hinaus");
            assert_eq!(ears[0].parts(10, &people[0].sound_sign(b"gruppe", 7, 9, body).unwrap()), None, "anderer Zähler");
        }
        for (i, who) in [(1, &people[1]), (2, &people[2])] {
            let answer = ears[i].answer(7, &max, 9, 0).unwrap();
            assert_eq!(ears[0].hear(&answer), Some(Heard::Answer { epoch: 7, device: who.identity_key(), counter: 9, missing: 0 }));
            assert_eq!(ears[3 - i].hear(&answer), None, "gilt nur dem Sender");
        }
    }

    /// Moritz knows the group's key like everybody. He cannot be Max.
    #[test]
    fn nobody_in_a_group_speaks_for_another() {
        let (people, mut ears) = group();
        let max = people[0].identity_key();
        let evil = ears.pop().unwrap();
        let forge = |ear: &Koppler, kind: u8, counter: u16, payload: &[u8]| {
            let epoch = &ear.epochs[0];
            let [high, low] = counter.to_be_bytes();
            ear.seal(epoch, b"teil", &max, &[kind, 7, ear.name(epoch, &max).unwrap(), high, low, 1], payload).unwrap()
        };
        let own = people[2].sound_sign(b"gruppe", 7, 3, b"Ich bin Max").unwrap();
        assert_eq!(ears[1].hear(&forge(&evil, GROUP_PART, 3, &own)), None, "mit seiner eigenen Unterschrift");
        assert_eq!(ears[1].hear(&forge(&evil, GROUP_PART, 3, b"Ich bin Max")), None, "zu kurz für eine");
        assert_eq!(ears[1].hear(&forge(&evil, GROUP_PART, 3, &[b"Ich bin Max", &[0u8; 64][..]].concat())), None);
        assert_eq!(ears[1].hear(&forge(&evil, PART, 3, b"Ich bin Max")), None, "als Nachricht zu zweit");
        // what Max really signed counts only where he said it
        for (conversation, epoch, counter) in [(&b"andere"[..], 7, 3), (b"gruppe", 6, 3), (b"gruppe", 7, 4)] {
            let elsewhere = people[0].sound_sign(conversation, epoch, counter, b"Ja").unwrap();
            assert_eq!(ears[1].hear(&forge(&evil, GROUP_PART, 3, &elsewhere)), None);
        }
        let right = people[0].sound_sign(b"gruppe", 7, 3, b"Ja").unwrap();
        assert!(matches!(ears[1].hear(&forge(&evil, GROUP_PART, 3, &right)), Some(Heard::Message { .. })), "Gegenprobe");
    }

    /// No two packets share their key: another counter, sender or kind is another ciphertext of the same text.
    #[test]
    fn never_the_same_key_twice() {
        let (max, erika) = pair();
        let mut seen = std::collections::HashSet::new();
        for counter in 0..200 {
            assert!(seen.insert(max.parts(counter, &[0; 40]).unwrap()[0][HEAD..].to_vec()));
            assert!(seen.insert(erika.parts(counter, &[0; 40]).unwrap()[0][HEAD..].to_vec()));
        }
        assert_eq!(max.parts(5, b"x"), max.parts(5, b"x"), "noch einmal gespielt: dieselben Bytes");
    }
}
