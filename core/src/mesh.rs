//! LiChat over Meshtastic radios (321eebee): the little of their protocol that is needed to hand a packet to a radio and to get
//! those of others from it. What goes on the air is LiChat's own sealed packet under a port number for private applications;
//! other radios pass it on and cannot read it. Written after the published protocol (meshtastic/protobufs: mesh.proto, portnums.proto).
//!
//! Everything read here comes from a device and from strangers: whatever does not fit is no event, never an error.

/// Port numbers 256 to 511 are free for applications of one's own.
const PORT: u64 = 317;
const ROUTING: u64 = 5;
/// No packet carries more. (The protocol says 233, the firmware refuses from 227 on: its own fields count, 2.7.26.)
pub const MOST: usize = 226;
const EVERYBODY: u32 = 0xffff_ffff;
const HOPS: u64 = 3;
/// A serial line or TCP: these two, the length in two bytes, the message.
const MARK: [u8; 2] = [0x94, 0xc3];
const LONGEST: usize = 512;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Seen {
    /// The radio has told everything about itself. false: nobody has chosen its region yet, it must not send.
    Ready(bool),
    /// A packet of LiChat from another radio.
    Packet(Vec<u8>),
    /// What was sent did not get out, or no radio heard it: the protocol's number for why.
    Failed(u32),
    /// Somebody has heard it.
    Heard,
}

enum Value<'a> {
    Number(u64),
    Bytes(&'a [u8]),
}

fn varint(data: &mut &[u8]) -> Option<u64> {
    let mut value = 0u64;
    for shift in (0..64).step_by(7) {
        let (first, rest) = data.split_first()?;
        *data = rest;
        value |= u64::from(first & 0x7f) << shift;
        if first & 0x80 == 0 {
            return Some(value);
        }
    }
    None
}

/// The fields of a message in their order; None: it is none.
fn fields(mut data: &[u8]) -> Option<Vec<(u64, Value<'_>)>> {
    let mut out = Vec::new();
    while !data.is_empty() {
        let tag = varint(&mut data)?;
        let length = match tag & 7 {
            0 => {
                out.push((tag >> 3, Value::Number(varint(&mut data)?)));
                continue;
            }
            1 => 8,
            2 => usize::try_from(varint(&mut data)?).ok()?,
            5 => 4,
            _ => return None,
        };
        if length > data.len() {
            return None;
        }
        let (value, rest) = data.split_at(length);
        data = rest;
        out.push((tag >> 3, match tag & 7 {
            2 => Value::Bytes(value),
            _ => Value::Number(value.iter().rev().fold(0, |n, b| n << 8 | u64::from(*b))),
        }));
    }
    Some(out)
}

/// As the protocol has it: of a field that comes twice the last one counts.
fn number(message: &[(u64, Value)], field: u64) -> u64 {
    message.iter().rev().find_map(|(f, v)| if let Value::Number(n) = v && *f == field { Some(*n) } else { None }).unwrap_or(0)
}

fn bytes<'a>(message: &[(u64, Value<'a>)], field: u64) -> Option<&'a [u8]> {
    message.iter().rev().find_map(|(f, v)| if let Value::Bytes(b) = v && *f == field { Some(*b) } else { None })
}

fn put_varint(out: &mut Vec<u8>, mut value: u64) {
    while value > 0x7f {
        out.push(value as u8 | 0x80);
        value >>= 7;
    }
    out.push(value as u8);
}

fn put_number(out: &mut Vec<u8>, field: u64, value: u64) {
    put_varint(out, field << 3);
    put_varint(out, value);
}

fn put_fixed(out: &mut Vec<u8>, field: u64, value: u32) {
    put_varint(out, field << 3 | 5);
    out.extend(value.to_le_bytes());
}

fn put_bytes(out: &mut Vec<u8>, field: u64, value: &[u8]) {
    put_varint(out, field << 3 | 2);
    put_varint(out, value.len() as u64);
    out.extend(value);
}

/// One radio, as this device talks to it.
pub struct Radio {
    nonce: u32,
    me: u32,
    region: u64,
    ready: bool,
    sent: Vec<u32>,
    line: Vec<u8>,
}

impl Radio {
    /// [nonce]: any number but 0, the radio repeats it when it has told everything.
    pub fn new(nonce: u32) -> Self {
        Self { nonce: nonce.max(1), me: 0, region: 0, ready: false, sent: Vec::new(), line: Vec::new() }
    }

    /// The first thing to say to it.
    pub fn hello(&self) -> Vec<u8> {
        let mut out = Vec::new();
        put_number(&mut out, 3, self.nonce.into());
        out
    }

    /// The last one.
    pub fn bye() -> Vec<u8> {
        let mut out = Vec::new();
        put_number(&mut out, 4, 1);
        out
    }

    /// Said every few minutes, or it takes the line for dead.
    pub fn alive() -> Vec<u8> {
        let mut out = Vec::new();
        put_bytes(&mut out, 7, &[]);
        out
    }

    /// [packet] to all in reach. [id]: a random number of its own. None: too long for one.
    pub fn send(&mut self, packet: &[u8], id: u32) -> Option<Vec<u8>> {
        if packet.len() > MOST || packet.is_empty() || id == 0 {
            return None;
        }
        let mut data = Vec::new();
        put_number(&mut data, 1, PORT);
        put_bytes(&mut data, 2, packet);
        let mut mesh = Vec::new();
        put_fixed(&mut mesh, 2, EVERYBODY);
        put_bytes(&mut mesh, 4, &data);
        put_fixed(&mut mesh, 6, id);
        put_number(&mut mesh, 9, HOPS);
        put_number(&mut mesh, 10, 1);          // tell me whether anybody heard it
        let mut out = Vec::new();
        put_bytes(&mut out, 1, &mesh);
        if self.sent.len() >= 32 {
            self.sent.remove(0);
        }
        self.sent.push(id);
        Some(out)
    }

    /// One message of the radio.
    pub fn read(&mut self, message: &[u8]) -> Option<Seen> {
        let message = fields(message)?;
        if let Some(info) = bytes(&message, 3) {
            self.me = number(&fields(info)?, 1) as u32;
        } else if let Some(config) = bytes(&message, 5) {
            if let Some(lora) = bytes(&fields(config)?, 6) {
                self.region = number(&fields(lora)?, 7);
            }
        } else if number(&message, 7) == u64::from(self.nonce) {
            self.ready = true;
            return Some(Seen::Ready(self.region != 0));
        } else if let Some(packet) = bytes(&message, 2) {
            return self.packet(packet);
        }
        None
    }

    fn packet(&self, packet: &[u8]) -> Option<Seen> {
        let packet = fields(packet)?;
        let data = fields(bytes(&packet, 4)?)?;
        let payload = bytes(&data, 2).unwrap_or(&[]);
        match number(&data, 1) {
            PORT if number(&packet, 1) as u32 != self.me && !payload.is_empty() => Some(Seen::Packet(payload.into())),
            ROUTING if self.sent.contains(&(number(&data, 6) as u32)) => match number(&fields(payload)?, 3) as u32 {
                0 => Some(Seen::Heard),
                why => Some(Seen::Failed(why)),
            },
            _ => None,
        }
    }

    /// A message as it goes over a serial line or TCP.
    pub fn framed(message: &[u8]) -> Vec<u8> {
        let mut out = MARK.to_vec();
        out.extend((message.len() as u16).to_be_bytes());
        out.extend(message);
        out
    }

    /// What came over such a line, in whatever pieces. Between the messages the radio may write its log.
    pub fn line(&mut self, data: &[u8]) -> Vec<Seen> {
        self.line.extend(data);
        let mut out = Vec::new();
        loop {
            let begin = self.line.windows(2).position(|w| w == MARK);
            let Some(begin) = begin else {
                let keep = self.line.len() - usize::from(self.line.last() == Some(&MARK[0]));
                self.line.drain(..keep);
                return out;
            };
            self.line.drain(..begin);
            if self.line.len() < 4 {
                return out;
            }
            let length = usize::from(u16::from_be_bytes([self.line[2], self.line[3]]));
            if length > LONGEST {
                self.line.drain(..2);          // no message after all
                continue;
            }
            if self.line.len() < 4 + length {
                return out;
            }
            let message: Vec<u8> = self.line.drain(..4 + length).skip(4).collect();
            out.extend(self.read(&message));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn from_radio(from: u32, port: u64, payload: &[u8], request: u32) -> Vec<u8> {
        let (mut data, mut mesh, mut out) = (Vec::new(), Vec::new(), Vec::new());
        put_number(&mut data, 1, port);
        put_bytes(&mut data, 2, payload);
        put_fixed(&mut data, 6, request);
        put_fixed(&mut mesh, 1, from);
        put_bytes(&mut mesh, 4, &data);
        put_bytes(&mut out, 2, &mesh);
        out
    }

    fn connected(region: u64) -> (Radio, Option<Seen>) {
        let mut radio = Radio::new(77);
        let (mut info, mut lora, mut config) = (Vec::new(), Vec::new(), Vec::new());
        put_number(&mut info, 1, 5);
        put_number(&mut lora, 7, region);
        put_bytes(&mut config, 6, &lora);
        for (field, value) in [(3, &info), (5, &config)] {
            let mut message = Vec::new();
            put_bytes(&mut message, field, value);
            assert_eq!(radio.read(&message), None);
        }
        let mut done = Vec::new();
        put_number(&mut done, 7, 77);
        let ready = radio.read(&done);
        (radio, ready)
    }

    #[test]
    fn says_when_it_may_send() {
        assert_eq!(connected(3).1, Some(Seen::Ready(true)));
        assert_eq!(connected(0).1, Some(Seen::Ready(false)));
    }

    #[test]
    fn only_packets_of_others_under_our_number() {
        let (mut radio, _) = connected(3);
        assert_eq!(radio.read(&from_radio(9, PORT, b"abc", 0)), Some(Seen::Packet(b"abc".into())));
        assert_eq!(radio.read(&from_radio(5, PORT, b"abc", 0)), None);          // my own
        assert_eq!(radio.read(&from_radio(9, 1, b"abc", 0)), None);             // a text of somebody else
        assert!(radio.send(&[1; 227], 4).is_none() && radio.send(&[1; 226], 4).is_some());
        assert_eq!(radio.read(&from_radio(5, ROUTING, &[], 4)), Some(Seen::Heard));
        assert_eq!(radio.read(&from_radio(5, ROUTING, &[0x18, 5], 4)), Some(Seen::Failed(5)));
        assert_eq!(radio.read(&from_radio(5, ROUTING, &[0x18, 5], 8)), None);   // not about mine
    }

    #[test]
    fn a_line_in_pieces_with_a_log_in_between() {
        let (mut radio, _) = connected(3);
        let mut line = b"INFO | \x94 log\n".to_vec();
        line.extend(Radio::framed(&from_radio(9, PORT, b"eins", 0)));
        line.extend([0x94, 0xc3, 0xff, 0xff]);
        line.extend(Radio::framed(&from_radio(9, PORT, b"zwei", 0)));
        let seen: Vec<Seen> = line.chunks(3).flat_map(|c| radio.line(c)).collect();
        assert_eq!(seen, [Seen::Packet(b"eins".into()), Seen::Packet(b"zwei".into())]);
    }

    #[test]
    fn whatever_comes_it_goes_on() {
        let (mut radio, _) = connected(3);
        let good = from_radio(9, PORT, &[7; 40], 0);
        let mut seed = 1u32;
        for _ in 0..200_000 {
            let mut bad = good.clone();
            for _ in 0..3 {
                seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
                let at = (seed >> 8) as usize % bad.len();
                bad[at] = (seed >> 24) as u8;
            }
            bad.truncate((seed >> 4) as usize % (bad.len() + 1));
            radio.read(&bad);
            radio.line(&bad);
        }
        assert!(radio.line.len() <= LONGEST + 4 + good.len());
        radio.line.clear();
        assert_eq!(radio.line(&Radio::framed(&good)), [Seen::Packet(vec![7; 40])]);
    }
}
