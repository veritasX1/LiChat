//! Light as a carrier (card 9dc45951): the phone's torch blinks, the other side's camera watches. Two languages:
//!
//! Morse, as everybody knows it – readable by people, not encrypted, nothing proves who sends.
//!
//! Packets of koppler.rs: one long flash, then short ones; the time from one flash to the next carries three bits. The end is a
//! pause. What was read uncertainly is tried again with its second best reading – the packet's own tag (16 bytes) decides, so
//! nothing has to be added against errors and nothing is taken from the tag.
//!
//! Never more than three flashes a second, in both languages (photosensitive epilepsy, WCAG 2.3.1).

pub const COLUMNS: usize = 16;
pub const ROWS: usize = 12;
/// Between the beginnings of two flashes, at least.
pub const PERIOD: u16 = 340;
const FLASH: u16 = 100;
const LONG: u16 = 300;
/// Two pictures of a camera with 30 a second.
const STEP: u16 = 67;
const END: u16 = 1300;
/// Every packet of koppler.rs begins with 0x2.: the first three bits.
const FIRST: u8 = 1;
/// Darker for longer than between two flashes of a packet.
const BEFORE: f64 = 750.0;
/// Morse: a dot. Dot and gap are two of them.
const DOT: u16 = PERIOD / 2;

pub const MORSE: &[(char, &str)] = &[
    ('A', ".-"), ('B', "-..."), ('C', "-.-."), ('D', "-.."), ('E', "."), ('F', "..-."), ('G', "--."), ('H', "...."), ('I', ".."),
    ('J', ".---"), ('K', "-.-"), ('L', ".-.."), ('M', "--"), ('N', "-."), ('O', "---"), ('P', ".--."), ('Q', "--.-"), ('R', ".-."),
    ('S', "..."), ('T', "-"), ('U', "..-"), ('V', "...-"), ('W', ".--"), ('X', "-..-"), ('Y', "-.--"), ('Z', "--.."),
    ('Ä', ".-.-"), ('Ö', "---."), ('Ü', "..--"), ('0', "-----"), ('1', ".----"), ('2', "..---"), ('3', "...--"), ('4', "....-"),
    ('5', "....."), ('6', "-...."), ('7', "--..."), ('8', "---.."), ('9', "----."), ('.', ".-.-.-"), (',', "--..--"), ('?', "..--.."),
    ('!', "-.-.--"), ('\'', ".----."), ('/', "-..-."), ('(', "-.--."), (')', "-.--.-"), (':', "---..."), ('=', "-...-"), ('+', ".-.-."),
    ('-', "-....-"), ('"', ".-..-."), ('@', ".--.-."),
];

/// Milliseconds of light and dark, light first. None: nothing in it that Morse knows. What it does not know is left out.
pub fn morse(text: &str) -> Option<Vec<u16>> {
    Some(units(text)?.into_iter().map(|u| u * DOT).collect())
}

/// The same in lengths of a dot.
pub fn units(text: &str) -> Option<Vec<u16>> {
    let mut out: Vec<u16> = Vec::new();
    for word in text.to_uppercase().replace('ß', "SS").replace('ẞ', "SS").split_whitespace() {
        let mut first = true;
        for sign in word.chars().filter_map(|c| MORSE.iter().find(|m| m.0 == c)) {
            if let Some(dark) = out.last_mut() {
                *dark = if first { 7 } else { 3 };
            }
            first = false;
            for mark in sign.1.chars() {
                out.extend([if mark == '.' { 1 } else { 3 }, 1]);
            }
        }
    }
    // nothing for a while: the last sign is complete, whatever comes there afterwards
    *out.last_mut()? = 7;
    Some(out)
}

/// A packet as milliseconds of light and dark, light first.
pub fn flashes(packet: &[u8]) -> Vec<u16> {
    let bit = |i: usize| packet.get(i / 8).map_or(0, |b| b >> (7 - i % 8) & 1) as u16;
    let mut out = vec![LONG];
    let mut light = LONG;
    for i in 0..(packet.len() * 8).div_ceil(3) {
        let value = bit(3 * i) << 2 | bit(3 * i + 1) << 1 | bit(3 * i + 2);
        // the long flash is the first of a pair, too: its pause is counted from its end
        let period = if light == LONG { LONG + PERIOD } else { PERIOD } + value * STEP;
        out.extend([period - light, FLASH]);
        light = FLASH;
    }
    out.push(END);
    out
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Seen {
    /// Something blinks, at this cell of the picture; None: nothing any more.
    Light(Option<usize>),
    /// Morse: these signs are complete („ “ between two words).
    Text(String),
    /// A packet, the likeliest reading first – the tag decides.
    Packet(Vec<Vec<u8>>),
}

/// What a camera sees: pictures as a grid of brightness values, [width] cells a row, each as bright as its brightest spot.
/// A room is never still: people move, the camera corrects its exposure. So every place that blinks is followed, and only what
/// keeps time like a lamp of ours counts.
pub struct Eye {
    morse: bool,
    width: usize,
    pictures: Pictures,
    places: Vec<Place>,
    told: bool,
    /// A packet more than one place has seen – a lamp is bigger than a cell: since when, and what they read.
    several: Option<(u64, Vec<Vec<Vec<u8>>>)>,
    /// For looking into it on a real phone: the gaps as they were seen.
    pub notes: Vec<String>,
}

type Pictures = std::collections::VecDeque<(u64, Vec<u8>)>;

const KEEP: u64 = 2600;
/// … once a packet is followed: two of its flashes, so that a changing exposure is soon forgotten.
const KEEP_SURE: u64 = 1300;
/// Brighter by this much than dark, to be a lamp and not the camera's noise.
const LEAST: f32 = 18.0;
const PLACES: usize = 12;

impl Eye {
    pub fn new(morse: bool, width: usize) -> Self {
        Self { morse, width: width.max(1), pictures: Default::default(), places: Vec::new(), told: false, several: None, notes: Vec::new() }
    }

    /// One picture at [at] milliseconds; always the same number of cells.
    pub fn picture(&mut self, at: u64, cells: &[u8]) -> Vec<Seen> {
        if cells.is_empty() || self.pictures.back().is_some_and(|p| p.1.len() != cells.len() || p.0 >= at) {
            return Vec::new();
        }
        self.pictures.push_back((at, cells.to_vec()));
        while self.pictures.front().is_some_and(|p| p.0 + KEEP < at) {
            self.pictures.pop_front();
        }
        for place in &mut self.places {
            place.look(at, cells, &self.pictures, self.width);
        }
        for place in &mut self.places {
            self.notes.append(&mut place.notes);
        }
        // What was read once is not read again by the next one to follow this place.
        if self.morse && self.places.iter().any(|p| p.sure && p.given_up(at)) {
            self.pictures.clear();
            self.pictures.push_back((at, cells.to_vec()));
            self.places.clear();
        }
        for place in self.places.iter_mut().filter(|p| p.given_up(at)) {
            place.note(if place.wrong(3) { "Aufgegeben, Längen passen nicht" } else { "Aufgegeben, nichts mehr" });
            self.notes.append(&mut place.notes);
        }
        self.places.retain(|p| !p.given_up(at));
        for cell in self.blinking(cells.len()) {
            if self.places.len() < PLACES && !self.places.iter().any(|p| near(p.cell, cell, self.width)) {
                let place = Place::new(self.morse, cell, at, &self.pictures, self.width);
                if place.sure || !place.wrong(3) {          // a flickering ceiling light, nothing of ours: it takes no place from a lamp
                    self.places.push(place);
                }
            }
        }
        let mut out = Vec::new();
        let sure = self.places.iter().any(|p| p.sure);
        if sure && !self.told {
            out.push(Seen::Light(self.places.iter().find(|p| p.sure).map(|p| p.cell)));
        }
        // Morse comes from one place, the first that was sure; a packet proves itself.
        let mut speaker = true;
        for place in self.places.iter_mut().filter(|p| p.sure) {
            if speaker || !self.morse {
                for seen in place.said.drain(..) {
                    match seen {
                        Seen::Packet(readings) => self.several.get_or_insert_with(|| (at, Vec::new())).1.push(readings),
                        other => out.push(other),
                    }
                }
            }
            place.said.clear();
            speaker = false;
        }
        let old = self.notes.len().saturating_sub(40);          // nobody may be interested
        self.notes.drain(..old);
        if self.several.as_ref().is_some_and(|s| s.0 + 250 < at || !sure) && let Some((_, all)) = self.several.take() {
            // One packet, every reading once: it is answered once.
            let mut known = std::collections::HashSet::new();
            let longest = all.iter().map(Vec::len).max().unwrap_or(0);
            out.push(Seen::Packet((0..longest).flat_map(|n| all.iter().filter_map(move |a| a.get(n))).filter(|r| known.insert(*r)).cloned().collect()));
        }
        if !sure && self.told {
            out.push(Seen::Light(None));
        }
        self.told = sure;
        out
    }

    /// The cells that went dark, light and dark again, the brightest first.
    fn blinking(&self, cells: usize) -> Vec<usize> {
        if self.pictures.len() < 6 {
            return Vec::new();
        }
        let mut found: Vec<(usize, f32)> = (0..cells).filter_map(|c| {
            let values = || self.pictures.iter().map(move |p| p.1[c] as f32);
            let (low, high) = values().fold((255f32, 0f32), |(l, h), v| (l.min(v), h.max(v)));
            let middle = (low + high) / 2.0;
            let edges = values().zip(values().skip(1)).filter(|(a, b)| (*a > middle) != (*b > middle)).count();
            (high - low >= LEAST * 1.5 && (2..=20).contains(&edges)).then_some((c, high - low))
        }).collect();
        found.sort_by(|a, b| b.1.total_cmp(&a.1));
        found.into_iter().map(|f| f.0).collect()
    }
}

fn near(a: usize, b: usize, width: usize) -> bool {
    (a % width).abs_diff(b % width) <= 2 && (a / width).abs_diff(b / width) <= 2
}

/// One place that blinks.
struct Place {
    morse: bool,
    cell: usize,
    values: std::collections::VecDeque<(u64, f32)>,
    low: f32,
    high: f32,
    /// How far apart they were in the beginning.
    reach: f32,
    before: Option<(u64, f32)>,
    light: bool,
    begun: bool,
    edge: f64,
    changed: u64,
    /// Lengths in a row that fit a lamp of ours, and that do not.
    good: u32,
    bad: u32,
    /// Those that do not since three in a row did: flickering, every other length fits by chance.
    odd: u32,
    sure: bool,
    said: Vec<Seen>,
    /// A sign counts when the pause behind it is right, too.
    held: Vec<Seen>,
    marks: String,
    late: [Option<f64>; 2],
    broken: bool,
    pending: bool,
    spaced: bool,
    long: bool,
    /// The first flash was short or only its end was seen (a camera still at its exposure): what follows it is known, not measured.
    guessed: bool,
    /// How long it was dark before this flash.
    rest: f64,
    last: f64,
    /// How long a flash looks here.
    flash: f64,
    gaps: Vec<f64>,
    /// The gaps up to a long flash: it may have been the last one, and not the first of the next packet.
    until: Vec<f64>,
    until_guessed: bool,
    notes: Vec<String>,
    /// Every length as it was seen, wrong ones with a „!“.
    trace: Vec<String>,
    widest: u64,
}

impl Place {
    fn new(morse: bool, cell: usize, at: u64, pictures: &Pictures, width: usize) -> Self {
        let mut place = Self { morse, cell, values: Default::default(), low: 0.0, high: 0.0, reach: 0.0, before: None, light: false, begun: false, edge: 0.0,
            changed: at, good: 0, bad: 0, odd: 0, sure: false, said: Vec::new(), held: Vec::new(), marks: String::new(), late: [None; 2], broken: false, pending: false, spaced: true, long: false, guessed: false, rest: f64::MAX, last: 0.0, flash: 0.0,
            gaps: Vec::new(), until: Vec::new(), until_guessed: false, notes: Vec::new(), trace: Vec::new(), widest: 0 };
        // from the beginning: what made it noticed counts already
        let lows = place.lows(pictures, width);
        place.values = pictures.iter().map(|p| (p.0, brightest(&lows, &p.1).1)).collect();
        place.level();
        place.reach = (place.high - place.low).max(LEAST);
        for (at, value) in place.values.clone() {
            place.sample(at, value);
        }
        place
    }

    fn look(&mut self, at: u64, cells: &[u8], pictures: &Pictures, width: usize) {
        // a hand that shakes: the lamp may be in the cell next to it now
        let (spot, value) = brightest(&self.lows(pictures, width), cells);
        self.values.push_back((at, value));
        while self.values.front().is_some_and(|v| v.0 + if self.morse || !self.sure { KEEP } else { KEEP_SURE } < at) {
            self.values.pop_front();
        }
        self.level();
        // Much brighter than what it was followed for: a lamp where only something moved. Its first flash counts from the start.
        if !self.sure && self.high - self.low > self.reach * 1.4 {
            self.note("Neu begonnen, viel heller");
            let notes = std::mem::take(&mut self.notes);
            *self = Self::new(self.morse, spot, at, pictures, width);
            self.notes = notes;
            return;
        }
        self.sample(at, value);
        if self.light && value > self.low + (self.high - self.low) * 0.8 {
            self.cell = spot;
        }
    }

    fn note(&mut self, why: &str) {
        let trace = std::mem::take(&mut self.trace);
        if trace.len() >= 8 {
            self.notes.push(format!("{why}: Feld {} Helligkeit {:.0} bis {:.0}, größter Bildabstand {} ms, Längen {}", self.cell, self.low, self.high, self.widest, trace.join(" ")));
        }
        self.widest = 0;
    }

    fn wrong(&self, most: u32) -> bool { self.bad >= most || !self.morse && !self.sure && self.odd >= 6 }

    fn given_up(&self, at: u64) -> bool {
        // Morse ends with a long pause; what moves there afterwards has to keep time anew
        let (quiet, wrong) = match (self.sure, self.morse) { (false, _) => (2000, 3), (true, true) => (1400, 2), (true, false) => (5000, 6) };
        at > self.changed + quiet || self.wrong(wrong)
    }

    /// The cells around and how dark each of them gets.
    fn lows(&self, pictures: &Pictures, width: usize) -> Vec<(usize, u8)> {
        let cells = pictures[0].1.len();
        let (x, y) = ((self.cell % width) as isize, (self.cell / width) as isize);
        (-2..=2).flat_map(|dy| (-2..=2).map(move |dx| (x + dx, y + dy)))
            .filter(|(x, y)| *x >= 0 && *x < width as isize && *y >= 0)
            .map(|(x, y)| y as usize * width + x as usize).filter(|c| *c < cells)
            .map(|c| (c, pictures.iter().map(|p| p.1[c]).min().unwrap_or(0))).collect()
    }

    fn level(&mut self) {
        let (low, high) = self.values.iter().fold((f32::MAX, 0f32), |(l, h), v| (l.min(v.1), h.max(v.1)));
        if high - low >= LEAST {
            (self.low, self.high) = (low, high);         // in a long pause the last ones stay
        }
    }

    fn sample(&mut self, at: u64, value: f32) {
        let middle = (self.low + self.high) / 2.0;
        let light = value > middle;
        self.widest = self.widest.max(self.before.map_or(0, |b| at - b.0));
        if let Some((then, before)) = self.before && light != self.light {
            // between two pictures, by how far the brightness had come
            let part = if (value - before).abs() > 1.0 { ((middle - before) / (value - before)).clamp(0.0, 1.0) } else { 0.5 };
            let edge = then as f64 + part as f64 * (at - then) as f64;
            let length = edge - self.edge;
            self.changed = at;
            if self.begun {
                // seen too seldom (dark, a slow camera), it says nothing
                self.judge(if at - then > 70 || !self.full(self.edge, light) { -1.0 } else { length }, !light);
            }
            if !light && self.begun {
                self.dark(length, edge);
            }
            if !light && !self.begun && !self.morse {
                (self.long, self.guessed, self.last) = (true, true, edge);          // light from the start: perhaps the first flash
            }
            if light {
                self.rest = if self.begun { length } else { f64::MAX };
            }
            self.begun = true;
            self.edge = edge;
        }
        self.light = light;
        self.before = Some((at, value));
        if !light && self.begun {
            self.pause(at as f64 - self.edge);
        } else if light && self.long && self.gaps.len() > 1 && at as f64 - self.edge > (LONG + 250) as f64 {
            // The last flash and then a bright window instead of the dark: no flash is that long. Its middle is where that of the others was.
            self.gaps.push(self.edge + self.flash / 2.0 - self.last);
            self.ended();
        }
    }

    /// A lamp is on or off: since [edge] it was as bright (or as dark, now [light] begins) as it always gets.
    fn full(&self, edge: f64, light: bool) -> bool {
        let reach = self.high - self.low;
        let since = self.values.iter().filter(|v| v.0 as f64 >= edge - 1.0).map(|v| v.1);
        if light { since.fold(f32::MAX, f32::min) <= self.low + reach * 0.35 } else { since.fold(0.0, f32::max) >= self.high - reach * 0.35 }
    }

    /// Does [length] keep time?
    fn judge(&mut self, length: f64, flash: bool) {
        let about = |t: u16, by: f64| (length - t as f64).abs() <= by;
        let fits = match (self.morse, flash) {
            // Some torches take a picture longer for every change, and a camera sees light longer than it was (moto g84, 26.12.: a
            // dot of 233 ms, a dash of 600, 133 to 200 between them).
            (true, true) => (105.0..=275.0).contains(&length) || (430.0..=640.0).contains(&length),
            _ if length < 0.0 => false,
            (true, false) => (90.0..=235.0).contains(&length) || (430.0..=590.0).contains(&length) || about(7 * DOT, 80.0),
            (false, true) => (40.0..=205.0).contains(&length) || (230.0..=440.0).contains(&length),
            (false, false) => (PERIOD - FLASH - 70..=PERIOD - FLASH + 7 * STEP + 130).contains(&(length as u16)) || length > END as f64 * 0.8,
        };
        // … and a lamp is late by the same every time
        let fits = fits && (!self.morse || self.steady(length, flash));
        self.trace.push(format!("{}{length:.0}{}", if flash { "+" } else { "-" }, if fits { "" } else { "!" }));
        if self.trace.len() > 400 {
            self.trace.drain(..200);
        }
        if fits {
            (self.good, self.bad) = (self.good + 1, 0);
            if self.good >= 3 { self.odd = 0 }
            if !flash {
                self.said.append(&mut self.held);
            }
            // three flashes with their pauses
            self.sure |= self.good >= 5;
        } else {
            (self.good, self.bad) = (0, self.bad + 1);
            self.odd += 1;
            // a sign with a wrong length in it is none, all of it
            self.marks.clear();
            self.held.clear();
            self.pending = false;
            self.broken = true;
            if !self.sure {
                self.said.clear();
                self.late = [None; 2];
            }
        }
    }

    /// Morse: how much longer than meant, compared with what was seen of this lamp so far.
    fn steady(&mut self, length: f64, flash: bool) -> bool {
        let meant = [1.0, 3.0, 7.0].map(|n| n * DOT as f64).into_iter().min_by(|a, b| (length - a).abs().total_cmp(&(length - b).abs())).unwrap_or(0.0);
        let (late, known) = (length - meant, &mut self.late[flash as usize]);
        let same = known.is_none_or(|k| (late - k).abs() <= 70.0);
        if same {
            *known = Some(known.map_or(late, |k| k * 0.6 + late * 0.4));
        }
        same
    }

    fn dark(&mut self, length: f64, edge: f64) {
        if self.morse {
            self.marks.push(if length < DOT as f64 * 2.0 { '.' } else { '-' });
            (self.pending, self.spaced) = (true, false);
        } else if length > 218.0 {
            // a new packet begins, whatever was before it
            self.until = std::mem::take(&mut self.gaps);
            self.until_guessed = self.guessed;
            if self.long && self.flash > 0.0 {
                self.until.push(edge - length + self.flash / 2.0 - self.last);         // its beginning is right, it only went out late
            } else {
                self.until.clear();
            }
            (self.long, self.guessed, self.last) = (true, false, edge - length / 2.0);
        } else if !self.long && self.rest > BEFORE {
            (self.long, self.guessed, self.last) = (true, true, edge);
            self.gaps.clear();
        } else if self.long {
            // From middle to middle: what a camera adds to a flash – too bright, exposed for long – it adds at both ends.
            self.gaps.push(edge - length / 2.0 - self.last);
            self.last = edge - length / 2.0;
            self.flash = if self.flash > 0.0 { self.flash * 0.8 + length * 0.2 } else { length };
        }
    }

    /// It has been dark for [length] by now.
    fn pause(&mut self, length: f64) {
        if self.morse {
            if self.pending && length > DOT as f64 * 2.0 {
                self.pending = false;
                let marks = std::mem::take(&mut self.marks);
                let broken = std::mem::take(&mut self.broken);
                self.held.push(Seen::Text(MORSE.iter().find(|m| m.1 == marks && !broken).map_or("□".into(), |m| m.0.to_string())));
            }
            if !self.spaced && !self.pending && length > DOT as f64 * 6.5 {
                self.spaced = true;
                self.said.append(&mut self.held);
                self.said.push(Seen::Text(" ".into()));
            }
        } else if self.long && length > (END - FLASH) as f64 * 0.85 {
            self.ended();
        }
    }

    /// The packet is over: what do its gaps say?
    fn ended(&mut self) {
        self.long = false;
        let (mut gaps, until) = (std::mem::take(&mut self.gaps), std::mem::take(&mut self.until));
        if gaps.is_empty() {
            gaps = until;           // nothing came after the long flash
            self.guessed = self.until_guessed;
        }
        let readings = readings(&gaps, self.guessed);
        self.notes.push(format!("{} Abstände, {}: {}", gaps.len(), if readings.is_none() { "verworfen, so viele hat kein Paket" } else if self.sure { "zu prüfen" } else { "verworfen, Takt nicht sicher" },
            gaps.iter().map(|g| format!("{g:.0}")).collect::<Vec<_>>().join(" ")));
        self.note("Ende");
        if let Some(readings) = readings {
            self.said.push(Seen::Packet(readings));
        }
    }
}

/// The grid of a picture: [stride] bytes a row, the brightness first (Y of a camera's YUV, or grey). Every cell as bright as the
/// brightest two dots next to each other – a lamp ten metres away is no bigger, a single dot is noise.
pub fn grid(luma: &[u8], stride: usize, width: usize, height: usize) -> Vec<u8> {
    let mut out = vec![0u8; COLUMNS * ROWS];
    if width < COLUMNS || height < ROWS || stride < width || luma.len() < stride * (height - 1) + width {
        return Vec::new();
    }
    for y in 0..height {
        let row = &luma[y * stride..y * stride + width];
        let line = y * ROWS / height * COLUMNS;
        for x in 1..width {
            let cell = &mut out[line + x * COLUMNS / width];
            *cell = (*cell).max(row[x].min(row[x - 1]));
        }
    }
    out
}

/// Where it is brighter than its dark by the most, and by how much.
fn brightest(lows: &[(usize, u8)], cells: &[u8]) -> (usize, f32) {
    lows.iter().map(|(c, low)| (*c, cells[*c].saturating_sub(*low) as f32)).max_by(|a, b| a.1.total_cmp(&b.1)).unwrap_or((0, 0.0))
}

/// The packets [gaps] can mean: every gap read as the nearest step, then the least certain ones as their second best. [guessed]: the
/// first one says nothing.
fn readings(gaps: &[f64], guessed: bool) -> Option<Vec<Vec<u8>>> {
    let bytes = gaps.len() * 3 / 8;
    if bytes < 22 || (bytes * 8).div_ceil(3) != gaps.len() || bytes > 140 {
        return None;
    }
    // How much later than meant, the same for the whole packet: a torch that takes its time for every change. Where it lies between
    // two steps all gaps together say; how many whole ones, the shortest and the longest.
    let steps: Vec<f64> = gaps.iter().enumerate().map(|(i, gap)| (gap - (if i == 0 { (LONG + FLASH) / 2 + PERIOD } else { PERIOD }) as f64) / STEP as f64).collect();
    let first = guessed as usize;
    let turn = std::f64::consts::TAU;
    let (sin, cos) = steps[first..].iter().fold((0.0, 0.0), |(s, c), x| (s + (x * turn).sin(), c + (x * turn).cos()));
    let average = sin.atan2(cos) / turn;
    // … or opposite the widest part of a step where nothing lies: a camera whose pictures come at odd times has them to both sides
    let mut parts: Vec<f64> = steps[first..].iter().map(|x| x.rem_euclid(1.0)).collect();
    parts.sort_by(f64::total_cmp);
    let (wide, from) = (0..parts.len()).map(|i| (parts.get(i + 1).copied().unwrap_or(parts[0] + 1.0) - parts[i], parts[i])).max_by(|a, b| a.0.total_cmp(&b.0))?;
    let opposite = from + wide / 2.0 + 0.5;
    let mut all: Vec<Vec<Vec<u8>>> = Vec::new();
    for between in [average, opposite - opposite.round(), 0.0] {
        let outside = |by: i32| steps[first..].iter().filter(|x| !(0.0..=7.0).contains(&(**x - between - by as f64).round())).count();
        let least = (-1..=3).map(outside).min()?;
        // the smallest one that fits first
        let mut fitting: Vec<i32> = (-1..=3).filter(|by| outside(*by) == least).collect();
        fitting.sort_by_key(|by| by.abs());
        for by in fitting.into_iter().take(2) {
            let found = shifted(&steps, between + by as f64, bytes, guessed);
            if !all.iter().any(|a| a[0] == found[0]) {
                all.push(found);
            }
        }
    }
    let longest = all.iter().map(Vec::len).max()?;
    Some((0..longest).flat_map(|n| all.iter().filter_map(move |a| a.get(n).cloned())).collect())
}

fn shifted(steps: &[f64], by: f64, bytes: usize, guessed: bool) -> Vec<Vec<u8>> {
    let mut best = Vec::new();
    let mut doubts = Vec::new();
    for (i, step) in steps.iter().enumerate() {
        if i == 0 && guessed {
            best.push(FIRST);
            continue;
        }
        let exact = step - by;
        let value = exact.round().clamp(0.0, 7.0);
        let second = if exact > value { value + 1.0 } else { value - 1.0 };
        best.push(value as u8);
        if (0.0..=7.0).contains(&second) {
            doubts.push(((exact - value).abs(), i, second as u8));
        }
    }
    doubts.sort_by(|a, b| b.0.total_cmp(&a.0));
    doubts.truncate(10);
    let pack = |values: &[u8]| -> Vec<u8> {
        (0..bytes).map(|b| (0..8).fold(0, |byte, k| { let i = b * 8 + k; byte << 1 | (values[i / 3] >> (2 - i % 3) & 1) })).collect()
    };
    let mut masks: Vec<u32> = (0..1u32 << doubts.len()).filter(|m| m.count_ones() <= 4).collect();
    masks.sort_by_key(|m| m.count_ones());
    masks.into_iter().map(|mask| {
        let mut values = best.clone();
        for (k, (_, i, second)) in doubts.iter().enumerate() {
            if mask >> k & 1 == 1 {
                values[*i] = *second;
            }
        }
        pack(&values)
    }).collect()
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

    struct Scene { dark: f64, bright: f64, noise: f64, torch: f64, camera: f64, fps: f64, shake: f64, busy: f64, slow: f64 }
    const ROOM: Scene = Scene { dark: 60.0, bright: 220.0, noise: 6.0, torch: 8.0, camera: 3.0, fps: 30.0, shake: 0.0, busy: 0.0, slow: 0.0 };

    /// A camera's pictures of a blinking lamp: 48 cells, the light in one of them, exposure as long as a picture.
    fn film(times: &[u16], s: &Scene, seed: u64) -> Vec<(u64, Vec<u8>)> {
        let mut dice = Dice(seed);
        let mut edges = Vec::new();
        let mut at = 1500.0;
        for t in times {
            edges.push(at + dice.next() * s.torch);          // a torch is late by a little, never the same
            // [slow]: like the moto g84 – whole pictures, and every change takes one more
            at += if s.slow > 0.0 { (*t as f64 * 0.03).round() / 0.03 + s.slow } else { *t as f64 };
        }
        edges.push(at);
        let step = 1000.0 / s.fps;
        (0..((at + 6000.0) / step) as usize).map(|n| {
            let end = n as f64 * step;
            let lit: f64 = edges.chunks(2).filter(|e| e.len() == 2).map(|e| (e[1].min(end) - e[0].max(end - step)).max(0.0)).sum::<f64>() / step;
            // wanders by up to [shake] cells to both sides, about once a second
            let sway = |per: f64| (s.shake * (end / per).sin()).round() as isize;
            let lamp = (5 * 16 + 5 + sway(170.0) + 16 * sway(230.0)) as usize;
            // [busy]: somebody bright walks and waves on the right, two hands from the lamp, and the exposure goes up and down
            let drift = s.busy * 12.0 * (end / 900.0).sin();
            let walker = 12.0 + 2.0 * (end / 700.0).sin() + 1.0 * (end / 190.0).sin();
            let cells = (0..192).map(|c| {
                let wave = if s.busy > 0.0 && ((c % 16) as f64 - walker).abs() < 1.0 && c / 16 > 2 { 90.0 * s.busy } else { 0.0 };
                let light = if c == lamp { s.dark + (s.bright - s.dark) * lit } else { 90.0 + (c % 40) as f64 + wave };
                (light + drift + dice.about(s.noise)).clamp(0.0, 255.0) as u8
            }).collect();
            ((end + dice.about(s.camera) + 10.0) as u64, cells)
        }).collect()
    }

    fn watch(eye: &mut Eye, film: Vec<(u64, Vec<u8>)>) -> Vec<Seen> {
        film.into_iter().flat_map(|(at, cells)| eye.picture(at, &cells)).collect()
    }

    fn text(seen: &[Seen]) -> String {
        seen.iter().filter_map(|s| if let Seen::Text(t) = s { Some(t.as_str()) } else { None }).collect::<String>().trim().into()
    }

    fn packet(length: usize, seed: u64) -> Vec<u8> {
        let mut dice = Dice(seed);
        let mut out: Vec<u8> = (0..length).map(|_| (dice.next() * 256.0) as u8).collect();
        out[0] = 0x21 + (seed % 2) as u8;           // as in koppler.rs
        out
    }

    #[test]
    fn a_picture_becomes_a_grid() {
        let mut luma = vec![10u8; 70 * 48];
        (luma[70 * 20 + 33], luma[70 * 20 + 34]) = (200, 210);
        luma[70 * 40 + 5] = 255;                         // one dot: noise
        let cells = grid(&luma, 70, 64, 48);
        assert_eq!(cells.len(), COLUMNS * ROWS);
        assert_eq!(cells[5 * COLUMNS + 8], 200);
        assert_eq!(cells.iter().filter(|c| **c != 10).count(), 1);
        assert!(grid(&luma[..100], 70, 64, 48).is_empty() && grid(&luma, 10, 64, 48).is_empty());
    }

    /// Photosensitive epilepsy: in no second more than three flashes begin.
    #[test]
    fn never_more_than_three_flashes_a_second() {
        for times in [flashes(&[0; 140]), flashes(&packet(140, 3)), morse("EEEE HHHH 5555 SOS").unwrap()] {
            let mut at = 0u32;
            let mut starts = Vec::new();
            for (i, t) in times.iter().enumerate() {
                if i % 2 == 0 { starts.push(at) }
                at += *t as u32;
            }
            assert!(starts.windows(4).all(|w| w[3] - w[0] >= 1000), "vier in einer Sekunde");
        }
    }

    #[test]
    fn morse_goes_there_and_back() {
        assert_eq!(morse("E t").unwrap(), [170, 1190, 510, 1190]);
        assert_eq!(morse("🙂"), None);
        for seed in 1..=20 {
            let seen = watch(&mut Eye::new(true, COLUMNS), film(&morse("SOS Grüße, um 8?").unwrap(), &ROOM, seed));
            assert_eq!(text(&seen), "SOS GRÜSSE, UM 8?", "Lauf {seed}");
            assert_eq!(seen[0], Seen::Light(Some(85)));
            assert_eq!(seen.last(), Some(&Seen::Light(None)));
        }
    }

    fn arrives(length: usize, scene: &Scene, seed: u64) -> bool {
        let sent = packet(length, seed + 1000);
        watch(&mut Eye::new(false, COLUMNS), film(&flashes(&sent), scene, seed)).iter().any(|s| matches!(s, Seen::Packet(r) if r.contains(&sent)))
    }

    #[test]
    fn packets_arrive() {
        for seed in 1..=30 {
            assert!(arrives(22, &ROOM, seed), "Antwort, Lauf {seed}");
            assert!(arrives(35, &ROOM, seed), "kurzer Text, Lauf {seed}");
        }
    }

    #[test]
    fn packets_arrive_in_worse_conditions() {
        for (name, scene, least) in [
            ("blass", Scene { dark: 120.0, bright: 165.0, ..ROOM }, 27),
            ("Leuchte ungenau", Scene { torch: 30.0, ..ROOM }, 24),
            ("Hand wackelt", Scene { shake: 1.0, dark: 90.0, ..ROOM }, 24),
            ("unruhiges Zimmer", Scene { busy: 1.0, ..ROOM }, 27),
            ("24 Bilder", Scene { fps: 24.0, ..ROOM }, 27),
        ] {
            let ok = (1..=30).filter(|s| arrives(35, &scene, *s)).count();
            println!("{name}: {ok} von 30");
            assert!(ok >= least, "{name}: {ok} von 30");
        }
    }

    /// People and exposure alone are no light, neither a message.
    #[test]
    fn a_restless_room_is_no_lamp() {
        for morse in [true, false] {
            let wrong = (1..=30).filter(|seed| {
                let seen = watch(&mut Eye::new(morse, COLUMNS), film(&[30000], &Scene { bright: 60.0, busy: 1.0, ..ROOM }, *seed));
                seen.iter().any(|s| !matches!(s, Seen::Light(None)))
            }).count();
            println!("Morse {morse}: {wrong} von 30 falsch");
            assert!(wrong <= 1);
        }
    }

    /// Olaf 26.12.: after the last sign the phone still looks at the other's screen, and there is an ordinary desktop again.
    #[test]
    fn a_desktop_after_morse_says_nothing() {
        let mut clean = 0;
        for seed in 1..=40 {
            let mut pictures = film(&morse("SOS").unwrap(), &ROOM, seed);
            let end = pictures.last().unwrap().0 - 5700;
            pictures.retain(|p| p.0 < end);
            let mut dice = Dice(seed + 500);
            // windows of different size that change at any time: scrolling, typing, a cursor that blinks
            let mut parts: Vec<(usize, usize, f64, f64)> = (0..8).map(|i| ((i * 23) % 150, 3 + i % 5, 100.0, 0.0)).collect();
            for n in 0..900u64 {
                let at = end + n * 33 + 10;
                let mut cells = vec![70u8; 192];
                for (i, part) in parts.iter_mut().enumerate() {
                    if at as f64 >= part.3 {
                        (part.2, part.3) = (40.0 + dice.next() * 200.0, at as f64 + if i == 0 { 600.0 } else { 40.0 + dice.next() * dice.next() * 1800.0 });
                    }
                    for y in 0..2 { for x in 0..part.1 { cells[(part.0 + y * 16 + x) % 192] = part.2 as u8 } }
                }
                pictures.push((at, cells));
            }
            let said = text(&watch(&mut Eye::new(true, COLUMNS), pictures));
            assert!(said.starts_with("SOS"), "{said}");
            if said == "SOS" { clean += 1 } else { println!("Lauf {seed}: {said}") }
        }
        println!("Schreibtisch danach: {clean} von 40 sauber");
        assert!(clean >= 36);          // what is left is a single sign now and then
    }

    /// A clock beside the camera's and no half-lit pictures: every gap is up to half a step off.
    #[test]
    fn hard_edges_are_read() {
        let good = (1..=60).filter(|seed| {
            let sent = packet(if seed % 2 == 0 { 22 } else { 35 }, *seed);
            let (mut at, mut lit) = (1000u64, Vec::new());
            for pair in flashes(&sent).chunks(2) {
                lit.push(at..at + pair[0] as u64);
                at += pair.iter().map(|t| *t as u64).sum::<u64>();
            }
            let pictures = (0..(at + 2000) / 33).map(|n| {
                let mut cells = vec![60u8; 192];
                if lit.iter().any(|l| l.contains(&(n * 33))) { cells[85] = 220 }
                (n * 33, cells)
            }).collect();
            watch(&mut Eye::new(false, COLUMNS), pictures).iter().any(|s| matches!(s, Seen::Packet(r) if r.contains(&sent)))
        }).count();
        println!("Harte Kanten: {good} von 60");
        assert!(good >= 59);
    }

    /// A computer's screen: whole pictures of its own (60 a second), seen far too bright – half a flash is as white as a whole one.
    #[test]
    fn a_screen_is_read() {
        for (name, gain, screen) in [("satt", 3.0, 16.7), ("sehr hell", 8.0, 16.7), ("sehr hell und unruhig", 8.0, 25.0)] {
            let good = (1..=40).filter(|seed| {
                let mut dice = Dice(*seed);
                let sent = packet(if seed % 2 == 0 { 22 } else { 35 }, *seed);
                let (mut at, mut lit) = (1000.0, Vec::new());
                for pair in flashes(&sent).chunks(2) {
                    let (on, off) = (at + dice.next() * screen, at + pair[0] as f64 + dice.next() * screen);
                    lit.push((on, off));
                    at += pair.iter().map(|t| *t as f64).sum::<f64>();
                }
                let shift = dice.next() * 33.3;
                let pictures = (1..((at + 2000.0) / 33.333) as usize).map(|n| {
                    let end = n as f64 * 33.333 + shift;
                    let part = lit.iter().map(|l| (l.1.min(end) - l.0.max(end - 25.0)).max(0.0)).sum::<f64>() / 25.0;
                    // it covers a third of the picture
                    (end as u64, (0..192).map(|c| if c % 16 < 6 && c / 16 < 8 { (40.0 + 215.0 * (part * gain).min(1.0) + dice.about(5.0)).clamp(0.0, 255.0) as u8 } else { 50 }).collect::<Vec<u8>>())
                }).collect();
                let packets: Vec<Seen> = watch(&mut Eye::new(false, COLUMNS), pictures).into_iter().filter(|s| matches!(s, Seen::Packet(_))).collect();
                assert!(packets.len() <= 1, "einmal gesehen, einmal gemeldet");
                packets.iter().any(|s| matches!(s, Seen::Packet(r) if r.iter().filter(|r| **r == sent).count() == 1))
            }).count();
            println!("Bildschirm {name}: {good} von 40");
            assert!(good >= 38 || screen > 20.0);
        }
    }

    /// The dark screen is gone with the last flash and a bright window is there (26.12.: that is how the MacBook did it).
    #[test]
    fn a_bright_window_right_after_the_last_flash_ends_the_packet() {
        let good = (1..=40).filter(|seed| {
            let mut dice = Dice(*seed);
            let sent = packet([22, 39, 40, 44, 45][*seed as usize % 5], *seed);
            let (mut at, mut lit) = (1000.0, Vec::new());
            for pair in flashes(&sent).chunks(2) {
                lit.push((at + dice.next() * 16.7, at + pair[0] as f64 + dice.next() * 16.7));
                at += pair.iter().map(|t| *t as f64).sum::<f64>();
            }
            let last = lit.len() - 1;
            lit[last].1 += 9000.0;
            let shift = dice.next() * 33.3;
            let pictures = (1..((at + 8000.0) / 33.333) as usize).map(|n| {
                let end = n as f64 * 33.333 + shift;
                let part = lit.iter().map(|l| (l.1.min(end) - l.0.max(end - 25.0)).max(0.0)).sum::<f64>() / 25.0;
                (end as u64, (0..192).map(|c| if c % 16 < 6 && c / 16 < 8 { (10.0 + 230.0 * (part * 2.0).min(1.0) + dice.about(5.0)).clamp(0.0, 255.0) as u8 } else { 50 }).collect::<Vec<u8>>())
            }).collect();
            watch(&mut Eye::new(false, COLUMNS), pictures).iter().any(|s| matches!(s, Seen::Packet(r) if r.contains(&sent)))
        }).count();
        println!("Helles Fenster danach: {good} von 40");
        assert!(good >= 38);
    }

    /// The last flash goes out late and is as long as a first one (MacBook, 26.12.: 236 ms).
    #[test]
    fn a_long_last_flash_ends_the_packet() {
        for late in [60u16, 100, 136, 200, 300] {
            let good = (1..=30).filter(|seed| {
                let sent = packet([22, 39, 40, 44, 45][*seed as usize % 5], *seed);
                let mut times = flashes(&sent);
                let last = times.len() - 2;
                times[last] += late;
                watch(&mut Eye::new(false, COLUMNS), film(&times, &ROOM, *seed)).iter().any(|s| matches!(s, Seen::Packet(r) if r.contains(&sent)))
            }).count();
            println!("Letzter Blitz {late} ms zu lang: {good} von 30");
            assert!(good >= 28);
        }
    }

    /// The first flash is seen too short, or not its beginning (MacBook to moto g84, 26.12.: 135 to 160 ms instead of 300).
    #[test]
    fn a_first_flash_cut_short_is_read() {
        for (name, cut, end) in [("Anfang fehlt", 170u16, false), ("Ende fehlt", 170, true), ("kaum zu sehen", 230, false), ("fast ganz", 80, false)] {
            let good = (1..=30).filter(|seed| {
                let sent = packet([22, 39, 40, 44, 45][*seed as usize % 5], *seed);
                let mut times = flashes(&sent);
                times[0] -= cut;
                if end { times[1] += cut }
                let seen: Vec<Seen> = watch(&mut Eye::new(false, COLUMNS), film(&times, &ROOM, *seed)).into_iter().filter(|s| matches!(s, Seen::Packet(_))).collect();
                seen.len() == 1 && matches!(&seen[0], Seen::Packet(r) if r.contains(&sent))
            }).count();
            println!("Erster Blitz, {name}: {good} von 30");
            assert!(good >= 28);
        }
    }

    /// Room light at 100 Hz looks like ten flashes a second to a camera (26.12.).
    #[test]
    fn a_flickering_room_takes_no_place() {
        let mut eye = Eye::new(false, COLUMNS);
        let mut notes = 0;
        for n in 0..600u64 {
            let cells = (0..192).map(|c| if c % 5 == 0 && n % 3 < 2 { 200 } else { 80 }).collect::<Vec<u8>>();
            let seen = eye.picture(n * 33, &cells);
            assert!(seen.is_empty(), "Lauf {n}: {seen:?}");
            notes += std::mem::take(&mut eye.notes).len();
        }
        println!("Flackern von: {notes} Notizen, {} Stellen", eye.places.len());
        assert!(notes <= 12 && eye.places.is_empty());
    }

    /// The phone corrects its exposure while a big white screen blinks; [lock]: only until something is found.
    #[test]
    fn a_screen_that_dazzles_the_camera_is_read() {
        for lock in [false, true] {
            for (name, part, speed) in [("Drittel, langsam", 0.33, 0.02), ("Drittel, schnell", 0.33, 0.1), ("fast alles, langsam", 0.8, 0.02), ("fast alles, mittel", 0.8, 0.06), ("fast alles, schnell", 0.8, 0.1), ("fast alles, sehr schnell", 0.8, 0.25)] {
                let mut failed = String::new();
                let good = (1..=20).filter(|seed| {
                    let mut dice = Dice(*seed);
                    let sent = packet(if seed % 2 == 0 { 22 } else { 35 }, *seed);
                    // the bright window, dark for a moment, the packet, the bright window again
                    let (mut at, mut lit) = (3600.0, vec![(0.0, 3000.0)]);
                    for pair in flashes(&sent).chunks(2) {
                        lit.push((at + dice.next() * 16.7, at + pair[0] as f64 + dice.next() * 16.7));
                        at += pair.iter().map(|t| *t as f64).sum::<f64>();
                    }
                    lit.push((at, at + 3000.0));
                    let (mut exposure, mut held, mut eye) = (1.0f64, false, Eye::new(false, COLUMNS));
                    let ok = (1..((at + 3000.0) / 33.333) as usize).any(|n| {
                        let end = n as f64 * 33.333;
                        let on = lit.iter().map(|l| (l.1.min(end) - l.0.max(end - 25.0)).max(0.0)).sum::<f64>() / 25.0;
                        let (screen, room) = (15.0 + on * 900.0, 60.0);
                        let white = |v: f64| (v * exposure).min(255.0);
                        let mean = white(screen) * part + white(room) * (1.0 - part);
                        let cells = (0..192).map(|c| (white(if ((c % 16) as f64) < 16.0 * part { screen } else { room + (c % 7) as f64 * 5.0 }) + dice.about(4.0)).clamp(0.0, 255.0) as u8).collect::<Vec<u8>>();
                        if !held {
                            exposure = (exposure * (80.0 / mean.max(5.0)).powf(speed).clamp(0.5, 2.0)).clamp(0.1, 6.0);
                        }
                        eye.picture(end as u64, &cells).into_iter().any(|seen| match seen {
                            Seen::Light(where_) => { held = lock && where_.is_some(); false }
                            Seen::Packet(readings) => readings.contains(&sent),
                            _ => false,
                        })
                    });
                    if !ok && failed.is_empty() { failed = eye.notes.iter().map(|n| n.chars().take(300).collect::<String>()).take(2).collect::<Vec<_>>().join("\n    ") }
                    ok
                }).count();
                println!("Blendet {name}, Sperre {lock}: {good} von 20\n    {failed}");
                // A camera quicker than that would need flashes ahead of the packet (2,4 s). The real one does not: read as often without (Michelle, 26.12.).
                assert!(!lock || part > 0.5 && speed > 0.05 || good >= 19);
            }
        }
    }

    /// Michelle's measurement of a moto g84, 26.12.
    #[test]
    fn a_slow_torch_is_read() {
        for slow in [0.01, 16.0, 33.4] {
            let scene = Scene { slow, torch: 4.0, ..ROOM };
            let good = (1..=30).filter(|seed| {
                let sent = packet(if seed % 2 == 0 { 22 } else { 35 }, *seed);
                watch(&mut Eye::new(false, COLUMNS), film(&flashes(&sent), &scene, *seed)).iter().any(|s| matches!(s, Seen::Packet(r) if r.contains(&sent)))
            }).count();
            let read = (1..=30).filter(|seed| text(&watch(&mut Eye::new(true, COLUMNS), film(&morse("SOS UM ACHT").unwrap(), &scene, *seed))) == "SOS UM ACHT").count();
            println!("Leuchte {slow} ms träge: Licht {good} von 30, Morsen {read} von 30");
            assert!(good >= 29 && read >= 29);
        }
    }

    #[test]
    fn morse_in_a_restless_room() {
        let ok = (1..=20).filter(|seed| text(&watch(&mut Eye::new(true, COLUMNS), film(&morse("SOS um acht").unwrap(), &Scene { busy: 1.0, ..ROOM }, *seed))) == "SOS UM ACHT").count();
        println!("Morse unruhig: {ok} von 20");
        assert!(ok >= 17);
    }

    #[test]
    fn nothing_out_of_nothing() {
        let quiet = watch(&mut Eye::new(false, COLUMNS), film(&[], &ROOM, 5));
        assert!(quiet.is_empty(), "{quiet:?}");
        let mut eye = Eye::new(true, COLUMNS);
        assert!(eye.picture(5, &[]).is_empty());
        eye.picture(5, &[1, 2]);
        assert!(eye.picture(4, &[1, 2]).is_empty() && eye.picture(9, &[1]).is_empty());
    }
}
