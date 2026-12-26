//! Morse as everybody knows it: a beeping tone (card 9dc45951). Readable by people, not encrypted, nothing proves who sends.
//! The ear finds pitch and speed itself, so it also reads other senders. Speech, music, typing and the tones of ton.rs have to
//! say nothing: only a single clean tone whose lengths all fit one speed counts, with short and long among them.

use crate::licht::{units, Seen, MORSE};
use std::collections::VecDeque;

const RATE: usize = 48000;
const PITCH: f64 = 650.0;
/// Fifteen words a minute.
const DOT: u16 = 80;
/// Rises and falls this long, so nothing clicks.
const SOFT: usize = RATE / 125;

const HOP: usize = RATE / 100;
const WINDOW: usize = HOP * 3;
const LOWEST: f32 = 350.0;
const BINS: usize = 16;
const APART: f32 = 50.0;
/// Hops that are looked back at for finding a sender: 8 s.
const KEEP: usize = 800;
/// Lengths in a row that have to fit one speed.
const ENOUGH: usize = 7;

/// Milliseconds of tone and silence, tone first.
pub fn times(text: &str) -> Option<Vec<u16>> {
    Some(units(text)?.into_iter().map(|u| u * DOT).collect())
}

/// 16 bit mono at 48 kHz.
pub fn sound(times: &[u16]) -> Vec<u8> {
    let mut out = Vec::new();
    for (i, time) in times.iter().enumerate() {
        let length = *time as usize * RATE / 1000;
        for n in 0..length {
            let edge = (n.min(length - n) as f64 / SOFT as f64).min(1.0);
            let loud = if i % 2 == 0 { (1.0 - (edge * std::f64::consts::PI).cos()) / 2.0 } else { 0.0 };
            let value = (n as f64 * PITCH / RATE as f64 * std::f64::consts::TAU).sin() * loud * 0.7;
            out.extend(((value * 32767.0) as i16).to_le_bytes());
        }
    }
    out
}

/// Listens to a microphone: 16 bit mono at 48 kHz, in pieces of any size.
pub struct Ear {
    rest: Vec<f32>,
    odd: Option<u8>,
    window: Vec<f32>,
    /// Per hop: how loud every pitch is.
    hops: VecDeque<[f32; BINS]>,
    since: usize,
    reader: Option<Reader>,
}

impl Default for Ear {
    fn default() -> Self { Self::new() }
}

impl Ear {
    pub fn new() -> Self {
        let window = (0..WINDOW).map(|n| 0.5 - 0.5 * (n as f32 / WINDOW as f32 * std::f32::consts::TAU).cos()).collect();
        Self { rest: Vec::new(), odd: None, window, hops: VecDeque::new(), since: 0, reader: None }
    }

    /// Seen::Light(Some) here means: somebody sends; None: nobody any more.
    pub fn hear(&mut self, pcm: &[u8]) -> Vec<Seen> {
        for byte in pcm {
            match self.odd.take() {
                None => self.odd = Some(*byte),
                Some(low) => self.rest.push(i16::from_le_bytes([low, *byte]) as f32 / 32768.0),
            }
        }
        let mut out = Vec::new();
        let mut at = 0;
        while at + WINDOW <= self.rest.len() {
            let hop = self.pitches(&self.rest[at..at + WINDOW]);
            at += HOP;
            self.hop(hop, &mut out);
        }
        self.rest.drain(..at);
        out
    }

    /// The amplitude of every pitch in one window.
    fn pitches(&self, part: &[f32]) -> [f32; BINS] {
        std::array::from_fn(|b| {
            let turn = 2.0 * (std::f32::consts::TAU * (LOWEST + b as f32 * APART) / RATE as f32).cos();
            let (mut one, mut two) = (0f32, 0f32);
            for (value, by) in part.iter().zip(&self.window) {
                (one, two) = (value * by + turn * one - two, one);
            }
            (one * one + two * two - turn * one * two).max(0.0).sqrt() * 4.0 / WINDOW as f32
        })
    }

    fn hop(&mut self, hop: [f32; BINS], out: &mut Vec<Seen>) {
        self.hops.push_back(hop);
        if self.hops.len() > KEEP {
            self.hops.pop_front();
        }
        if let Some(reader) = &mut self.reader {
            reader.hop(&hop, out);
            if reader.over() {
                self.reader = None;
                self.hops.clear();
                out.push(Seen::Light(None));
            }
            return;
        }
        self.since += 1;
        if self.since < 10 || self.hops.len() < 30 {
            return;
        }
        self.since = 0;
        if let Some((mut reader, from)) = self.find() {
            out.push(Seen::Light(Some(reader.pitch)));
            for hop in self.hops.iter().skip(from) {
                reader.hop(hop, out);
            }
            if reader.over() {
                self.hops.clear();
                out.push(Seen::Light(None));
            } else {
                self.reader = Some(reader);
            }
        }
    }

    /// A sender among what was heard last, and the hop it begins at.
    fn find(&self) -> Option<(Reader, usize)> {
        let pitch = (0..BINS).max_by(|a, b| {
            let loud = |i: usize| self.hops.iter().map(|h| h[i]).fold(0f32, f32::max);
            loud(*a).total_cmp(&loud(*b))
        })?;
        let mut sorted: Vec<f32> = self.hops.iter().map(|h| h[pitch]).collect();
        sorted.sort_by(f32::total_cmp);
        // As loud as its tones are, not as its loudest moment; tones make up a fifth of the time at least.
        let peak = sorted[sorted.len() * 95 / 100];
        if peak < 0.003 {
            return None;
        }
        let half = peak / 2.0;
        let mut lengths: Vec<(bool, usize, usize)> = Vec::new();          // tone, hops, from
        for (i, hop) in self.hops.iter().enumerate() {
            let tone = hop[pitch] > half;
            match lengths.last_mut() {
                Some(last) if last.0 == tone => last.1 += 1,
                _ => lengths.push((tone, 1, i)),
            }
        }
        // The last one may go on; a silence that is long already may count.
        let last = lengths.pop()?;
        if !last.0 && last.1 >= 40 {
            lengths.push(last);
        }
        let mut from = lengths.len();
        while from > 0 && lengths.len() - from < 40 {
            // Nothing else may sound, neither with the tone nor between: speech has many pitches, a melody goes on with another one.
            let (tone, long, begin) = lengths[from - 1];
            let clean = (begin..begin + long).filter(|i| {
                let all: f32 = self.hops[*i].iter().map(|v| v * v).sum();
                let near: f32 = (pitch.saturating_sub(1)..=(pitch + 1).min(BINS - 1)).map(|b| self.hops[*i][b].powi(2)).sum();
                if tone { near > all * 0.85 } else { all < peak * peak * 0.6 }
            }).count();
            if clean * 10 < long * 9 {
                break;
            }
            from -= 1;
        }
        let lengths = &lengths[from..];
        if lengths.len() < ENOUGH {
            return None;
        }
        // The longest run up to now that keeps one speed.
        (0..=lengths.len() - ENOUGH).find_map(|skip| {
            let part = &lengths[skip..];
            // cut off where the memory begins: nobody knows how long it was
            if !part[0].0 || part[0].2 == 0 {
                return None;
            }
            // A sender is as loud every time, from the beginning of a tone to its end; what is struck or sung is not.
            let louds: Vec<(f32, f32)> = part.iter().filter(|p| p.0).map(|(_, long, begin)| {
                let mean = |from: usize, to: usize| (from..to).map(|i| self.hops[i][pitch]).sum::<f32>() / (to - from) as f32;
                let half = (long / 2).max(1);
                (mean(*begin, begin + half), mean(begin + long - half, begin + long))
            }).collect();
            let (low, high) = louds.iter().fold((f32::MAX, 0f32), |(l, h), (a, b)| (l.min(a + b), h.max(a + b)));
            if high > low * 1.8 || louds.iter().any(|(a, b)| a.max(*b) > a.min(*b) * 1.45) {
                return None;
            }
            let (unit, late) = speed(part)?;
            Some((Reader::new(pitch, peak, unit, late), part[0].2))
        })
    }
}

/// The dot's length in hops and how much longer than meant the tones are (a room rings, a silence is shorter by the same).
fn speed(lengths: &[(bool, usize, usize)]) -> Option<(f32, f32)> {
    let mut best: Option<(f32, f32, f32)> = None;
    for unit in (16..=80).map(|u| u as f32 / 4.0) {
        for late in (-1..=4).map(|l| l as f32 * unit / 10.0) {
            let mut off = 0f32;
            let mut count = [[0; 2]; 2];          // silences and tones, short and long
            for (i, (tone, hops, _)) in lengths.iter().enumerate() {
                let length = *hops as f32 + if *tone { -late } else { late };
                let n = if length < 2.0 * unit { 1.0 } else if length < 5.0 * unit || *tone { 3.0 } else { 7.0 };
                // (the last silence goes on: nobody knows yet how long it gets)
                if n < 7.0 && (*tone || i + 1 < lengths.len()) { count[*tone as usize][(n == 3.0) as usize] += 1 }
                // between two words everybody pauses as they like, and the last silence goes on
                let by = if n == 7.0 || (!*tone && i + 1 == lengths.len() && length > 3.0 * unit) { 0.0 } else { (length - n * unit).abs() / (0.35 * unit + 0.15 * n * unit + 0.4) };
                off = off.max(by);
            }
            // short and long tones, or short and long silences, else any beeping has some speed
            if off <= 1.0 && count.iter().any(|c| c[0] > 0 && c[1] > 0) && best.is_none_or(|b| off < b.2) {
                best = Some((unit, late, off));
            }
        }
    }
    best.map(|b| (b.0, b.1))
}

/// Reads one sender.
struct Reader {
    pitch: usize,
    peak: f32,
    unit: f32,
    late: f32,
    tone: bool,
    length: usize,
    marks: String,
    held: Vec<Seen>,
    bad: u32,
    begun: bool,
    word: bool,
    /// The tone before: how long, and how long it was meant.
    before: (f32, f32),
}

impl Reader {
    fn new(pitch: usize, peak: f32, unit: f32, late: f32) -> Self {
        Self { pitch, peak, unit, late, tone: false, length: 0, marks: String::new(), held: Vec::new(), bad: 0, begun: false, word: false, before: (0.0, 0.0) }
    }

    fn over(&self) -> bool {
        self.bad >= 2 || (!self.tone && self.length as f32 > (self.unit * 15.0).max(150.0))
    }

    fn hop(&mut self, hop: &[f32; BINS], out: &mut Vec<Seen>) {
        let loud = hop[self.pitch];
        let tone = loud > self.peak * if self.tone { 0.45 } else { 0.55 };
        if tone {
            self.peak = self.peak * 0.98 + loud.max(self.peak * 0.7) * 0.02;
        }
        if tone == self.tone {
            self.length += 1;
        } else {
            if self.begun {
                self.judge(self.tone, self.length as f32);
                if tone {
                    out.append(&mut self.held);
                }
            }
            (self.tone, self.length, self.begun) = (tone, 1, true);
        }
        if self.begun && !tone {
            let silence = self.length as f32 + self.late;
            if !self.marks.is_empty() && silence > self.unit * 2.0 {
                let marks = std::mem::take(&mut self.marks);
                self.held.push(Seen::Text(MORSE.iter().find(|m| m.1 == marks).map_or("□".into(), |m| m.0.to_string())));
                self.word = true;
            }
            if self.word && silence > self.unit * 5.0 {
                self.word = false;
                out.append(&mut self.held);
                out.push(Seen::Text(" ".into()));
            }
        }
    }

    fn judge(&mut self, tone: bool, hops: f32) {
        let units = (hops + if tone { -self.late } else { self.late }) / self.unit;
        let fits = (0.4..=1.7).contains(&units) || (2.2..=4.2).contains(&units) || (!tone && units >= 5.0);
        if !fits {
            self.bad += 1;
            // a sign with a wrong length in it is none
            self.marks.clear();
            self.held.clear();
            return;
        }
        self.bad = 0;
        let meant = if units < 2.0 { 1.0 } else if units < 5.0 { 3.0 } else { 0.0 };
        if tone {
            self.marks.push(if meant == 1.0 { '.' } else { '-' });
            self.late = (self.late * 0.8 + (hops - meant * self.unit) * 0.2).clamp(-self.unit * 0.2, self.unit * 0.6);
        } else if meant > 0.0 && self.before.1 > 0.0 {
            // A hand gets faster and slower. A tone and its silence together are as long as meant, however much the room rings.
            self.unit = (self.unit * 0.9 + (hops + self.before.0) / (meant + self.before.1) * 0.1).clamp(3.5, 22.0);
        }
        self.before = (hops, if tone { meant } else { 0.0 });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Dice(u64);
    impl Dice {
        fn next(&mut self) -> f64 {
            self.0 = self.0.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            (self.0 >> 33) as f64 / (1u64 << 31) as f64
        }
        fn about(&mut self, spread: f64) -> f64 { (self.next() - self.next()) * spread }
    }

    fn pcm(samples: &[f64]) -> Vec<u8> {
        samples.iter().flat_map(|s| ((s.clamp(-1.0, 1.0) * 32767.0) as i16).to_le_bytes()).collect()
    }

    /// Somebody sends in a room: quiet before and after, noise, an echo.
    fn room(text: &str, dot: f64, pitch: f64, loud: f64, noise: f64, echo: f64, hand: f64, seed: u64) -> Vec<f64> {
        let mut dice = Dice(seed);
        let mut out = vec![0.0; RATE];
        for (i, u) in units(text).unwrap().iter().enumerate() {
            let length = ((*u as f64 + dice.about(hand)) * dot * RATE as f64 / 1000.0) as usize;
            out.extend((0..length).map(|n| {
                let edge = (n.min(length - n) as f64 / SOFT as f64).min(1.0);
                if i % 2 == 0 { (n as f64 * pitch / RATE as f64 * std::f64::consts::TAU).sin() * loud * edge } else { 0.0 }
            }));
        }
        out.extend(vec![0.0; RATE * 3]);
        for (after, by) in [(1100, 0.6), (2300, 0.4), (3700, 0.25)] {
            for i in (after..out.len()).rev() { out[i] += out[i - after] * by * echo }
        }
        out.iter().map(|s| s + dice.about(noise)).collect()
    }

    fn read(sound: &[f64]) -> String {
        let mut ear = Ear::new();
        pcm(sound).chunks(9601).flat_map(|p| ear.hear(p)).filter_map(|s| if let Seen::Text(t) = s { Some(t) } else { None }).collect::<String>().trim().into()
    }

    #[test]
    fn there_and_back() {
        for text in ["SOS", "JA", "OK", "KOMME GLEICH", "UM 18:30 AM BAHNHOF?", "HI", "NEIN"] {
            let mut ear = Ear::new();
            let mut all = vec![0u8; RATE];
            all.extend(sound(&times(text).unwrap()));
            all.extend(vec![0u8; RATE * 5]);
            let seen: Vec<Seen> = all.chunks(9600).flat_map(|p| ear.hear(p)).collect();
            let said: String = seen.iter().filter_map(|s| if let Seen::Text(t) = s { Some(t.as_str()) } else { None }).collect();
            assert_eq!(said.trim(), text);
            assert_eq!((seen.first().map(|s| matches!(s, Seen::Light(Some(_)))), seen.last()), (Some(true), Some(&Seen::Light(None))));
        }
        assert!(times("SOS").unwrap().iter().map(|t| *t as u32).sum::<u32>() < 3000);
    }

    #[test]
    fn other_senders_and_rooms() {
        let text = "CQ DE MAX K";
        for (name, dot, pitch, loud, noise, echo, hand) in [("langsam", 120.0, 500.0, 0.3, 0.01, 0.0, 0.0), ("schnell", 50.0, 800.0, 0.3, 0.01, 0.0, 0.0),
            ("leise", 80.0, 650.0, 0.02, 0.01, 0.0, 0.0), ("Rauschen", 80.0, 650.0, 0.2, 0.3, 0.0, 0.0), ("Hall", 80.0, 650.0, 0.2, 0.01, 1.0, 0.0),
            ("von Hand", 90.0, 620.0, 0.3, 0.02, 0.3, 0.25), ("schiefer Ton", 80.0, 973.0, 0.2, 0.02, 0.3, 0.1)] {
            let good = (1..=20).filter(|seed| { let r = read(&room(text, dot, pitch, loud, noise, echo, hand, *seed)); if r != text && *seed < 4 { println!("  {r}") } r == text }).count();
            println!("Ton {name}: {good} von 20");
            assert!(good >= if hand > 0.2 { 16 } else { 19 }, "{name}");
        }
    }

    /// What is no Morse: speech (many pitches, syllables), a melody, typing, beeping, noise, the tones of ton.rs.
    #[test]
    fn nothing_out_of_other_sounds() {
        let mut said = 0;
        for seed in 1..=20u64 {
            let mut dice = Dice(seed);
            let (mut voice, mut tune, mut keys, mut beeps) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
            while voice.len() < RATE * 30 {
                let (long, base, loud) = (RATE / 20 + (dice.next() * RATE as f64 * 0.25) as usize, 90.0 + dice.next() * 130.0, 0.1 + dice.next() * 0.3);
                let formant = 300.0 + dice.next() * 700.0;
                voice.extend((0..long).map(|n| (1..12).map(|h| { let f = base * h as f64; (n as f64 * f / RATE as f64 * std::f64::consts::TAU).sin() * (-((f - formant) / 250.0).powi(2)).exp() }).sum::<f64>() * loud));
                voice.extend(vec![0.0; (dice.next() * dice.next() * RATE as f64 * 0.4) as usize]);
            }
            while tune.len() < RATE * 30 {
                let (long, f) = (RATE / 8 * (1 + (dice.next() * 3.0) as usize), 440.0 * 2f64.powf((dice.next() * 14.0).floor() / 12.0));
                tune.extend((0..long).map(|n| (n as f64 * f / RATE as f64 * std::f64::consts::TAU).sin() * 0.3 * (1.0 - n as f64 / long as f64 * 0.6)));
            }
            while keys.len() < RATE * 30 {
                keys.extend((0..RATE / 50).map(|n| dice.about(0.5) * (1.0 - n as f64 / 960.0)));
                keys.extend(vec![0.0; (RATE as f64 * (0.05 + dice.next() * 0.3)) as usize]);
            }
            while beeps.len() < RATE * 30 {
                beeps.extend((0..RATE / 5).map(|n| (n as f64 * 800.0 / RATE as f64 * std::f64::consts::TAU).sin() * 0.3));
                beeps.extend(vec![0.0; RATE * 4 / 5]);
            }
            for (name, sound) in [("Sprache", voice), ("Melodie", tune), ("Tippen", keys), ("Piepen", beeps)] {
                let r = read(&sound.iter().map(|s| s + dice.about(0.005)).collect::<Vec<_>>());
                if !r.is_empty() { said += 1; println!("{name} {seed}: {r}") }
            }
        }
        println!("Andere Geräusche: {said} von 80 gaben Zeichen");
        assert!(said <= 2);
    }
}
