//! The encrypted backup (f164, docs/SICHERUNG.md): one file for both systems, and what a device needs to come back with it.
//!
//! File: [`MAGIC`] · 1 version · 16 salt of the code · 32 salt of this file = the head, then pieces of 1 MiB, each AES-256-GCM with
//! its number and „this is the last one“ in the nonce and the head as additional data. Swapped, missing or cut off: noticed.
//! Inside: 4 length · head (JSON, the app's) · 8 size · the data, one after the other.

use std::fs::File;
use std::io::{Read, Seek, SeekFrom, Write};
use std::path::Path;

use aes_gcm::aead::{AeadInPlace, KeyInit};
use hmac::{Hmac, Mac};
use openmls::prelude::{LeafNodeIndex, SignatureScheme};
use openmls_basic_credential::SignatureKeyPair;
use openmls_rust_crypto::OpenMlsRustCrypto;
use openmls_traits::{OpenMlsProvider, crypto::OpenMlsCrypto, random::OpenMlsRand, signatures::Signer};
use sha2::{Sha256, Sha512};

use crate::datei::FileError;
use crate::{CIPHERSUITE, Device, Error, Started};

const MAGIC: &[u8; 16] = b"LICHATSICHERUNG\n";
const VERSION: u8 = 1;
const HEAD: usize = 16 + 1 + 16 + 32;
const PIECE: usize = 1024 * 1024;
const TAG: usize = 16;
const ROUNDS: u32 = 300_000;
/// Digits of the code: just under 100 bits.
pub const DIGITS: usize = 30;
/// More than any head needs; a damaged length must not ask for gigabytes.
const HEAD_MOST: usize = 1 << 20;

fn random<const N: usize>() -> Result<[u8; N], FileError> {
    OpenMlsRustCrypto::default().rand().random_array().map_err(|_| FileError::Storage("Zufall".into()))
}

/// A new code. Every digit equally likely.
pub fn new_code() -> Result<String, FileError> {
    let mut code = String::with_capacity(DIGITS);
    while code.len() < DIGITS {
        code.extend(random::<64>()?.iter().filter(|b| **b < 250).map(|b| char::from(b'0' + b % 10)).take(DIGITS - code.len()));
    }
    Ok(code)
}

/// PBKDF2-HMAC-SHA-512, its first 32 bytes. Spaces and dashes in the code do not count.
pub fn key_of(code: &str, salt: &[u8; 16]) -> Result<[u8; 32], FileError> {
    let digits: String = code.chars().filter(|c| !c.is_whitespace() && *c != '-').collect();
    if digits.len() != DIGITS || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return Err(FileError::Altered);
    }
    let start = <Hmac<Sha512> as Mac>::new_from_slice(digits.as_bytes()).map_err(|_| FileError::Altered)?;
    let mut last = start.clone().chain_update(salt).chain_update(1u32.to_be_bytes()).finalize().into_bytes();
    let mut sum = last;
    for _ in 1..ROUNDS {
        last = start.clone().chain_update(last).finalize().into_bytes();
        sum.iter_mut().zip(last).for_each(|(s, l)| *s ^= l);
    }
    Ok(sum[..32].try_into().unwrap())
}

pub fn new_salt() -> Result<[u8; 16], FileError> {
    random()
}

fn cipher(key: &[u8; 32], head: &[u8; HEAD]) -> aes_gcm::Aes256Gcm {
    let mut mac = <Hmac<Sha256> as Mac>::new_from_slice(key).unwrap();
    mac.update(b"LiChat-Sicherung-Datei-1");
    mac.update(head);
    aes_gcm::Aes256Gcm::new(&mac.finalize().into_bytes())
}

fn nonce(number: u32, last: bool) -> [u8; 12] {
    let mut n = [0u8; 12];
    n[7..11].copy_from_slice(&number.to_be_bytes());
    n[11] = last as u8;
    n
}

pub struct Writer {
    out: File,
    cipher: aes_gcm::Aes256Gcm,
    head: [u8; HEAD],
    number: u32,
    piece: Vec<u8>,
}

impl Writer {
    /// Into [out], from where it stands. [key]: [`key_of`] the code with [salt].
    pub fn new(mut out: File, key: &[u8; 32], salt: &[u8; 16]) -> Result<Self, FileError> {
        let mut head = [0u8; HEAD];
        head[..16].copy_from_slice(MAGIC);
        head[16] = VERSION;
        head[17..33].copy_from_slice(salt);
        head[33..].copy_from_slice(&random::<32>()?);
        out.write_all(&head)?;
        Ok(Self { out, cipher: cipher(key, &head), head, number: 0, piece: Vec::with_capacity(PIECE + TAG) })
    }

    fn flush(&mut self, last: bool) -> Result<(), FileError> {
        let tag = self.cipher.encrypt_in_place_detached(&nonce(self.number, last).into(), &self.head, &mut self.piece).map_err(|_| FileError::Altered)?;
        self.out.write_all(&self.piece)?;
        self.out.write_all(&tag)?;
        self.piece.clear();
        self.number = self.number.checked_add(1).ok_or_else(|| FileError::Storage("zu groß".into()))?;
        Ok(())
    }

    fn put(&mut self, mut data: &[u8]) -> Result<(), FileError> {
        while !data.is_empty() {
            if self.piece.len() == PIECE {
                self.flush(false)?;          // only when more follows: the last one is marked
            }
            let n = data.len().min(PIECE - self.piece.len());
            self.piece.extend_from_slice(&data[..n]);
            data = &data[n..];
        }
        Ok(())
    }

    fn begin(&mut self, head: &str, size: u64) -> Result<(), FileError> {
        if head.len() > HEAD_MOST {
            return Err(FileError::Storage("Kopf zu groß".into()));
        }
        self.put(&(head.len() as u32).to_be_bytes())?;
        self.put(head.as_bytes())?;
        self.put(&size.to_be_bytes())
    }

    pub fn add(&mut self, head: &str, data: &[u8]) -> Result<(), FileError> {
        self.begin(head, data.len() as u64)?;
        self.put(data)
    }

    /// A whole file. One that gets shorter meanwhile ruins the backup: said, not hidden.
    pub fn add_file(&mut self, head: &str, source: &Path) -> Result<(), FileError> {
        let mut input = File::open(source)?;
        let mut left = input.metadata()?.len();
        self.begin(head, left)?;
        let mut piece = vec![0u8; 256 * 1024];
        while left > 0 {
            let n = left.min(piece.len() as u64) as usize;
            input.read_exact(&mut piece[..n])?;
            self.put(&piece[..n])?;
            left -= n as u64;
        }
        Ok(())
    }

    pub fn finish(mut self) -> Result<(), FileError> {
        self.flush(true)?;
        self.out.flush()?;
        // what an Android folder hands out may be a pipe, which cannot be synced
        match self.out.sync_all() {
            Err(e) if !matches!(e.kind(), std::io::ErrorKind::InvalidInput | std::io::ErrorKind::Unsupported) => Err(e.into()),
            _ => Ok(()),
        }
    }
}

struct Entry {
    head: String,
    at: u64,
    size: u64,
}

pub struct Reader {
    input: File,
    cipher: aes_gcm::Aes256Gcm,
    head: [u8; HEAD],
    /// Bytes of the content, without heads and tags of the pieces.
    all: u64,
    /// The piece opened last.
    open: Option<(u64, Vec<u8>)>,
    entries: Vec<Entry>,
}

/// The salt of the code: with it the key for [`Reader::new`]. Not a backup: Altered.
pub fn salt_of(input: &mut File) -> Result<[u8; 16], FileError> {
    let mut head = [0u8; HEAD];
    input.seek(SeekFrom::Start(0))?;
    match input.read_exact(&mut head) {
        Err(e) if e.kind() == std::io::ErrorKind::UnexpectedEof => return Err(FileError::Altered),
        other => other?,
    }
    if &head[..16] != MAGIC || head[16] != VERSION {
        return Err(FileError::Altered);
    }
    Ok(head[17..33].try_into().unwrap())
}

impl Reader {
    /// Reads the whole file once: only what is whole and right gets used at all.
    pub fn new(mut input: File, key: &[u8; 32]) -> Result<Self, FileError> {
        salt_of(&mut input)?;
        let mut head = [0u8; HEAD];
        input.seek(SeekFrom::Start(0))?;
        input.read_exact(&mut head)?;
        let sealed = input.metadata()?.len() - HEAD as u64;
        let pieces = sealed.div_ceil((PIECE + TAG) as u64);
        let all = sealed.checked_sub(pieces * TAG as u64).filter(|all| pieces > 0 && pieces <= u32::MAX as u64 && (pieces == 1 || *all > (pieces - 1) * PIECE as u64)).ok_or(FileError::Altered)?;
        let mut reader = Self { input, cipher: cipher(key, &head), head, all, open: None, entries: Vec::new() };
        for n in 0..pieces {
            reader.piece(n)?;
        }
        let mut at = 0;
        while at < all {
            let length = u32::from_be_bytes(reader.exactly(at, 4)?.try_into().unwrap()) as usize;
            if length > HEAD_MOST {
                return Err(FileError::Altered);
            }
            let said = String::from_utf8(reader.exactly(at + 4, length)?).map_err(|_| FileError::Altered)?;
            let size = u64::from_be_bytes(reader.exactly(at + 4 + length as u64, 8)?.try_into().unwrap());
            let begin = at + 12 + length as u64;
            at = begin.checked_add(size).filter(|end| *end <= all).ok_or(FileError::Altered)?;
            reader.entries.push(Entry { head: said, at: begin, size });
        }
        Ok(reader)
    }

    fn piece(&mut self, number: u64) -> Result<&[u8], FileError> {
        if self.open.as_ref().is_none_or(|(n, _)| *n != number) {
            self.open = None;
            let begin = number * PIECE as u64;
            let size = (self.all - begin).min(PIECE as u64) as usize;
            let mut piece = vec![0u8; size];
            let mut tag = [0u8; TAG];
            self.input.seek(SeekFrom::Start(HEAD as u64 + number * (PIECE + TAG) as u64))?;
            self.input.read_exact(&mut piece)?;
            self.input.read_exact(&mut tag)?;
            let last = begin + size as u64 == self.all;
            self.cipher.decrypt_in_place_detached(&nonce(number as u32, last).into(), &self.head, &mut piece, &tag.into()).map_err(|_| FileError::Altered)?;
            self.open = Some((number, piece));
        }
        Ok(&self.open.as_ref().unwrap().1)
    }

    fn copy(&mut self, mut at: u64, mut left: u64, to: &mut impl Write) -> Result<(), FileError> {
        if at.checked_add(left).is_none_or(|end| end > self.all) {
            return Err(FileError::Altered);
        }
        while left > 0 {
            let inside = (at % PIECE as u64) as usize;
            let piece = self.piece(at / PIECE as u64)?;
            let n = left.min((piece.len() - inside) as u64) as usize;
            to.write_all(&piece[inside..inside + n])?;
            at += n as u64;
            left -= n as u64;
        }
        Ok(())
    }

    fn exactly(&mut self, at: u64, size: usize) -> Result<Vec<u8>, FileError> {
        let mut out = Vec::with_capacity(size);
        self.copy(at, size as u64, &mut out)?;
        Ok(out)
    }

    /// Head and size of every part, in order.
    pub fn parts(&self) -> Vec<(String, u64)> {
        self.entries.iter().map(|e| (e.head.clone(), e.size)).collect()
    }

    pub fn read(&mut self, part: usize) -> Result<Vec<u8>, FileError> {
        let (at, size) = self.entries.get(part).map(|e| (e.at, e.size)).ok_or(FileError::Altered)?;
        self.exactly(at, size as usize)
    }

    /// A part into the file [target], which does not stay when it fails.
    pub fn read_into(&mut self, part: usize, target: &Path) -> Result<(), FileError> {
        let (at, size) = self.entries.get(part).map(|e| (e.at, e.size)).ok_or(FileError::Altered)?;
        let mut out = File::create(target)?;
        self.copy(at, size, &mut out).and_then(|_| Ok(out.sync_all()?)).inspect_err(|_| drop(std::fs::remove_file(target)))
    }
}

// ------------------------------------------------------------------------------------------ coming back

const DOMAIN: &[u8] = b"LiChat-Rueckkehr-1\n";

/// „I am this device now“: signed once by the device the backup is of. After it that one's key stands on no list any more.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Return {
    pub old: Vec<u8>,
    pub new: Vec<u8>,
    /// Seconds, as the new device says.
    pub time: u64,
    /// The key packages it is taken in with, and no others: the server might still have some of the lost device. The one with the
    /// name alone, and the one with the whole address once there is one. Both are last-resort ones, good for every conversation.
    pub packages: Vec<Vec<u8>>,
}

impl Device {
    /// The same device without anything it ever agreed on with others: name, address and signature key. This goes into the backup –
    /// an older state of the conversations would use keys a second time.
    pub fn bare(&self) -> Result<Device, Error> {
        let mut fresh = Device::new(self.identity())?;
        self.signer.store(fresh.provider.storage()).map_err(crate::mls)?;
        fresh.signer = SignatureKeyPair::read(fresh.provider.storage(), &self.signer.to_public_vec(), CIPHERSUITE.signature_algorithm())
            .ok_or_else(|| Error::Malformed("Signaturschlüssel".into()))?;
        fresh.credential.signature_key = fresh.signer.to_public_vec().into();
        fresh.home = self.home.clone();
        Ok(fresh)
    }

    /// This device, out of a backup, hands over to [new]: 32 old key · 32 new key · 8 time · 1 count · per package 4 length + it · 64
    /// Ed25519 of the old key. It names no conversation: the server carries it and is not to learn who is in which.
    pub fn hand_over(&self, new: &Device, time: u64) -> Result<Vec<u8>, Error> {
        if new.identity() != self.identity() || new.home() != self.home() || new.identity_key() == self.identity_key() {
            return Err(Error::Malformed("Übergabe an ein anderes Konto".into()));
        }
        let mut packages = vec![new.last_resort_key_package()?];
        if new.home().is_some() {
            packages.push(new.last_resort_key_package_for_others()?);
        }
        let mut body = [self.identity_key(), new.identity_key(), time.to_be_bytes().to_vec(), vec![packages.len() as u8]].concat();
        for package in packages {
            body.extend((package.len() as u32).to_be_bytes());
            body.extend(package);
        }
        let signature = self.signer.sign(&[DOMAIN, &body].concat()).map_err(crate::mls)?;
        Ok([body, signature].concat())
    }

    /// Takes the device [old] out and the one that [`Device::hand_over`] named in, with exactly that [package] – one commit, as in
    /// [`Device::take_in_again`]. Whether the new key is on that person's list is for the app to say first. [packet]: the whole of what it said;
    /// where there are roles (rollen.rs) everybody checks it, else a changed LiChat could put its own device in an administrator's place.
    pub fn replace_device(&mut self, conversation: &[u8], old: &[u8], package: &[u8], packet: &[u8]) -> Result<Started, Error> {
        let (package, name) = self.check_package(package)?;
        let members = self.identities(conversation)?;
        let was = members.iter().find(|(_, key)| key == old).ok_or_else(|| Error::Malformed("kein solches Gerät im Gespräch".into()))?;
        if was.0 != crate::shown(self.home.as_deref(), &name) {
            return Err(Error::InvalidKeyPackage("anderer Name".into()));
        }
        if members.iter().any(|(_, key)| key.as_slice() == package.leaf_node().signature_key().as_slice()) {
            return Err(Error::InvalidKeyPackage("schon im Gespräch".into()));
        }
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let own = group.own_leaf_index();
        let leaves: Vec<LeafNodeIndex> = group.members().filter(|m| m.index != own && m.signature_key == old).map(|m| m.index).collect();
        if leaves.is_empty() {
            return Err(Error::Malformed("das bin ich".into()));
        }
        let names: Vec<String> = group.members().filter(|m| !leaves.contains(&m.index)).filter_map(|m| crate::raw_name(&m.credential)).chain([name]).collect();
        if crate::mixed(self.home.as_deref(), &names) {
            return Err(Error::Malformed("kurze Namen neben fremden Adressen".into()));
        }
        self.swap(conversation, &leaves, &[package], packet)
    }
}

/// Signature, form and that the packages are the new device's own. Whether it may come back is for the app to say.
pub fn check_return(bytes: &[u8]) -> Result<Return, Error> {
    let wrong = || Error::Malformed("Rückkehr".into());
    let (body, signature) = bytes.split_at_checked(bytes.len().saturating_sub(64)).ok_or_else(wrong)?;
    let mut rest = body;
    let mut take = |n: usize| -> Result<Vec<u8>, Error> {
        let (value, after) = rest.split_at_checked(n).ok_or_else(wrong)?;
        rest = after;
        Ok(value.to_vec())
    };
    let (old, new) = (take(32)?, take(32)?);
    let time = u64::from_be_bytes(take(8)?.try_into().unwrap());
    let count = take(1)?[0];
    let mut packages = Vec::new();
    for _ in 0..count {
        let length = u32::from_be_bytes(take(4)?.try_into().unwrap()) as usize;
        packages.push(take(length)?);
    }
    OpenMlsRustCrypto::default().crypto()
        .verify_signature(SignatureScheme::ED25519, &[DOMAIN, body].concat(), &old, signature).map_err(|_| wrong())?;
    if !rest.is_empty() || old == new || !(1..=2).contains(&count) {
        return Err(wrong());
    }
    for package in &packages {
        if Device::key_package_owner(package)?.1 != new {
            return Err(wrong());
        }
    }
    Ok(Return { old, new, time, packages })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn folder(name: &str) -> std::path::PathBuf {
        let f = std::env::temp_dir().join(format!("lichat-sicherung-{}-{name}", std::process::id()));
        std::fs::create_dir_all(&f).unwrap();
        f
    }

    #[test]
    fn code() {
        let code = new_code().unwrap();
        assert!(code.len() == DIGITS && code.bytes().all(|b| b.is_ascii_digit()));
        assert_ne!(code, new_code().unwrap());
        // hashlib.pbkdf2_hmac("sha512", b"0123456789" * 3, bytes(range(16)), 300000, 32)
        let salt: [u8; 16] = std::array::from_fn(|i| i as u8);
        let key = key_of("01234 56789 01234-56789 01234 56789", &salt).unwrap();
        assert_eq!(key.iter().map(|b| format!("{b:02x}")).collect::<String>(), "4144334c1cf7ee1eb3464b578765b2e53b88864fd38ca9b492f8b541fd841614");
        for wrong in ["", "0123", "01234567890123456789012345678a", "0123456789012345678901234567890"] {
            assert_eq!(key_of(wrong, &salt), Err(FileError::Altered));
        }
    }

    fn whole(f: &Path, key: &[u8; 32], sizes: &[usize]) -> Vec<Vec<u8>> {
        let data: Vec<Vec<u8>> = sizes.iter().map(|s| (0..*s).map(|i| (i * 31 % 251) as u8).collect()).collect();
        let mut w = Writer::new(File::create(f.join("s")).unwrap(), key, &[3; 16]).unwrap();
        for (i, d) in data.iter().enumerate() {
            let head = format!("{{\"n\":{i}}}");
            if i % 2 == 0 { w.add(&head, d).unwrap() } else {
                std::fs::write(f.join("q"), d).unwrap();
                w.add_file(&head, &f.join("q")).unwrap()
            }
        }
        w.finish().unwrap();
        data
    }

    #[test]
    fn there_and_back() {
        let f = folder("hin");
        // 19: head and lengths of a part; the first ones end exactly on, before and behind the edge of a piece
        for sizes in [vec![], vec![0], vec![PIECE - 19], vec![PIECE - 18], vec![PIECE - 20, 1], vec![10, 3 * PIECE + 7, 0, 5]] {
            let data = whole(&f, &[5; 32], &sizes);
            let mut input = File::open(f.join("s")).unwrap();
            assert_eq!(salt_of(&mut input).unwrap(), [3; 16]);
            let mut r = Reader::new(input, &[5; 32]).unwrap();
            assert_eq!(r.parts(), sizes.iter().enumerate().map(|(i, s)| (format!("{{\"n\":{i}}}"), *s as u64)).collect::<Vec<_>>());
            for (i, d) in data.iter().enumerate().rev() {
                assert!(r.read(i).unwrap() == *d);
                r.read_into(i, &f.join("z")).unwrap();
                assert!(std::fs::read(f.join("z")).unwrap() == *d);
            }
            assert_eq!(r.read(data.len()), Err(FileError::Altered));
        }
        std::fs::remove_dir_all(f).unwrap();
    }

    #[test]
    fn altered() {
        let f = folder("anders");
        whole(&f, &[5; 32], &[2 * PIECE + 100]);
        let good = std::fs::read(f.join("s")).unwrap();
        let reads = |bytes: &[u8], key: u8| {
            std::fs::write(f.join("t"), bytes).unwrap();
            Reader::new(File::open(f.join("t")).unwrap(), &[key; 32]).map(|_| ())
        };
        assert_eq!(reads(&good, 5), Ok(()));
        assert_eq!(reads(&good, 6), Err(FileError::Altered));
        for at in [0, 16, 20, 40, HEAD, HEAD + PIECE, good.len() - 1] {
            let mut bad = good.clone();
            bad[at] ^= 1;
            assert_eq!(reads(&bad, 5), Err(FileError::Altered), "{at}");
        }
        let whole_piece = PIECE + TAG;
        assert_eq!(reads(&good[..HEAD + 2 * whole_piece], 5), Err(FileError::Altered));         // cut off between two pieces
        for cut in [0, 10, HEAD, HEAD + 1, HEAD + TAG, good.len() - 1] {
            assert_eq!(reads(&good[..cut], 5), Err(FileError::Altered), "{cut}");
        }
        assert_eq!(reads(&[&good[..], b"x"].concat(), 5), Err(FileError::Altered));
        let swapped = [&good[..HEAD], &good[HEAD + whole_piece..HEAD + 2 * whole_piece], &good[HEAD..HEAD + whole_piece], &good[HEAD + 2 * whole_piece..]].concat();
        assert_eq!(reads(&swapped, 5), Err(FileError::Altered));
        // the same key, another file: no piece of one fits into the other
        whole(&f, &[5; 32], &[2 * PIECE + 100]);
        let other = std::fs::read(f.join("s")).unwrap();
        assert_eq!(reads(&[&good[..HEAD + whole_piece], &other[HEAD + whole_piece..]].concat(), 5), Err(FileError::Altered));
        std::fs::remove_dir_all(f).unwrap();
    }

    /// Two backups of the same state with the same key (the device keeps it for the automatic ones): not one piece alike (Michelle 28.12.).
    #[test]
    fn never_the_same_twice() {
        let f = folder("zweimal");
        whole(&f, &[5; 32], &[2 * PIECE + 100]);
        let one = std::fs::read(f.join("s")).unwrap();
        whole(&f, &[5; 32], &[2 * PIECE + 100]);
        let two = std::fs::read(f.join("s")).unwrap();
        assert_eq!(one.len(), two.len());
        assert_eq!(one[..33], two[..33]);
        assert_ne!(one[33..HEAD], two[33..HEAD]);
        // not the same bytes, and not the same key stream either: that would show as equal bytes at the same place
        let same = one[HEAD..].iter().zip(&two[HEAD..]).filter(|(a, b)| a == b).count();
        assert!(same < one.len() / 200, "{same}");
        for (a, b) in one[HEAD..].chunks(PIECE + TAG).zip(two[HEAD..].chunks(PIECE + TAG)) {
            assert_ne!(a, b);
        }
        std::fs::remove_dir_all(f).unwrap();
    }

    fn fresh(old: &Device) -> Device {
        let mut new = Device::new(old.identity()).unwrap();
        if let Some(home) = old.home() {
            new.set_home(home).unwrap();
        }
        new
    }

    #[test]
    fn comes_back() {
        let (mut erika, mut max) = (Device::new("erika").unwrap(), Device::new("max").unwrap());
        for d in [&mut erika, &mut max] {
            d.set_home("example.org").unwrap();
        }
        let started = erika.start_conversation(&max.key_packages(1).unwrap()).unwrap();
        let cid = max.join(&started.welcome).unwrap();
        max.encrypt(&cid, b"vorher").unwrap();
        // the backup: the same key, no conversation
        let bare = max.bare().unwrap();
        assert_eq!((bare.identity_key(), bare.identity(), bare.home(), bare.conversations().len()), (max.identity_key(), "max", Some("example.org"), 0));
        let old = Device::load(&bare.save(&[1; 32]).unwrap(), &[1; 32]).unwrap();
        let mut new = fresh(&old);
        let asked = old.hand_over(&new, 1_800_000_000).unwrap();
        // sealed and opened: what the packages need stays with the device
        new = Device::load(&new.save(&[2; 32]).unwrap(), &[2; 32]).unwrap();
        let said = check_return(&asked).unwrap();
        assert_eq!((&said.old, &said.new, said.time, said.packages.len()), (&max.identity_key(), &new.identity_key(), 1_800_000_000, 2));
        for at in 0..asked.len() {
            let mut bad = asked.clone();
            bad[at] ^= 1;
            assert!(check_return(&bad).is_err(), "{at}");
        }
        for cut in [0, 63, 64, 100, asked.len() - 1] {
            assert!(check_return(&asked[..cut]).is_err());
        }
        // the same package for a second conversation, and the other one for a conversation with whole addresses
        let second = erika.start_conversation(&max.key_packages(1).unwrap()).unwrap();
        max.join(&second.welcome).unwrap();
        let third = erika.start_conversation_with_others(&[("max@example.org".into(), max.key_packages_for_others(1).unwrap().remove(0))]).unwrap();
        max.join(&third.welcome).unwrap();
        let mut both = Vec::new();
        for (id, package) in [(&cid, &said.packages[0]), (&second.conversation, &said.packages[0]), (&third.conversation, &said.packages[1])] {
            let started = erika.replace_device(id, &said.old, package, &[]).unwrap();
            erika.accept(id).unwrap();
            let keys: Vec<Vec<u8>> = erika.identities(id).unwrap().into_iter().map(|(_, k)| k).collect();
            assert!(keys.contains(&said.new) && !keys.contains(&said.old));
            assert_eq!(new.join(&started.welcome).unwrap(), *id);
            let packet = new.encrypt(id, b"wieder da").unwrap();
            assert!(matches!(erika.receive(&packet).unwrap(), crate::Received::Message { payload, sender, .. } if payload == b"wieder da" && sender == "max"));
            both.push(erika.encrypt(id, b"nur neu").unwrap());
            assert!(erika.replace_device(id, &said.old, package, &[]).is_err());          // once more changes nothing
            assert!(matches!(max.receive(&started.conversation).unwrap(), crate::Received::Removed { .. }));         // the lost one is out
        }
        for packet in both {
            assert!(max.receive(&packet).is_err());
        }
    }

    #[test]
    fn nobody_else_comes_back() {
        let (mut erika, mut max, bernd) = (Device::new("erika").unwrap(), Device::new("max").unwrap(), Device::new("bernd").unwrap());
        let started = erika.start_conversation(&max.key_packages(1).unwrap()).unwrap();
        let cid = max.join(&started.welcome).unwrap();
        assert!(max.hand_over(&bernd, 1).is_err());
        assert!(max.hand_over(&max.bare().unwrap(), 1).is_err());
        let new = fresh(&max);
        assert!(erika.replace_device(&cid, &max.identity_key(), &bernd.last_resort_key_package().unwrap(), &[]).is_err());
        assert!(erika.replace_device(&cid, &bernd.identity_key(), &new.last_resort_key_package().unwrap(), &[]).is_err());
        assert!(erika.replace_device(&cid, &erika.identity_key(), &fresh(&erika).last_resort_key_package().unwrap(), &[]).is_err());
        // a package of the lost device among those of the new one
        let mut body = [max.identity_key(), new.identity_key(), 1u64.to_be_bytes().to_vec(), vec![1]].concat();
        let package = max.last_resort_key_package().unwrap();
        body.extend((package.len() as u32).to_be_bytes());
        body.extend(package);
        let signature = max.signer.sign(&[DOMAIN, &body].concat()).unwrap();
        assert!(check_return(&[body, signature].concat()).is_err());
    }

    /// Longer by less than a piece may be: said, not a crash.
    #[test]
    fn longer_than_it_was() {
        for more in [1, 16, 17, 40] {
            let f = folder(&format!("laenger{more}"));
            whole(&f, &[5; 32], &[PIECE - 34]);
            let mut o = std::fs::OpenOptions::new().append(true).open(f.join("s")).unwrap();
            std::io::Write::write_all(&mut o, &vec![9; more]).unwrap();
            assert!(Reader::new(File::open(f.join("s")).unwrap(), &[5; 32]).is_err(), "{more}");
        }
    }
}
