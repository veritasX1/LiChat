//! Large attachments through files, piece by piece (52726d8e): Android's own AES-GCM keeps everything in memory until the end –
//! with a 67 MB file the phone ran out of it. The format is the one of every attachment: nonce (12) ‖ AES-256-GCM ‖ tag (16).

use std::fs::File;
use std::io::{Read, Write};
use std::path::Path;

use aes_gcm::aes::Aes256;
use aes_gcm::aes::cipher::{BlockEncrypt, KeyInit, KeyIvInit, StreamCipher};
use ghash::GHash;
use ghash::universal_hash::UniversalHash;
use sha2::{Digest, Sha256};

const PIECE: usize = 256 * 1024;        // a multiple of 16: GHASH pads only the last piece
const NONCE: usize = 12;
const TAG: usize = 16;

#[derive(Debug, PartialEq)]
pub enum FileError {
    /// Not what the sender announced or sealed.
    Altered,
    /// The storage: full, gone, not allowed.
    Storage(String),
}

impl From<std::io::Error> for FileError {
    fn from(e: std::io::Error) -> Self {
        FileError::Storage(e.to_string())
    }
}

struct Gcm {
    stream: ctr::Ctr32BE<Aes256>,
    hash: GHash,
    mask: [u8; TAG],
    aad: u64,
    len: u64,
}

impl Gcm {
    fn new(key: &[u8; 32], nonce: &[u8; NONCE], aad: &[u8]) -> Self {
        let aes = Aes256::new(key.into());
        let mut h = [0u8; 16];
        aes.encrypt_block((&mut h).into());
        let mut counter = [0u8; 16];
        counter[..NONCE].copy_from_slice(nonce);
        counter[15] = 1;
        let mut mask = counter;
        aes.encrypt_block((&mut mask).into());
        counter[15] = 2;
        let mut hash = GHash::new((&h).into());
        hash.update_padded(aad);
        Self { stream: ctr::Ctr32BE::<Aes256>::new(key.into(), (&counter).into()), hash, mask, aad: aad.len() as u64, len: 0 }
    }

    fn tag(mut self) -> [u8; TAG] {
        let mut lengths = [0u8; 16];
        lengths[..8].copy_from_slice(&(self.aad * 8).to_be_bytes());
        lengths[8..].copy_from_slice(&(self.len * 8).to_be_bytes());
        self.hash.update(&[lengths.into()]);
        let mut tag: [u8; TAG] = self.hash.finalize().into();
        for (t, m) in tag.iter_mut().zip(self.mask) {
            *t ^= m;
        }
        tag
    }
}

/// Fills [buffer] as far as the file goes.
fn fill(input: &mut impl Read, buffer: &mut [u8]) -> std::io::Result<usize> {
    let mut have = 0;
    while have < buffer.len() {
        match input.read(&mut buffer[have..]) {
            Ok(0) => break,
            Ok(n) => have += n,
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => {}
            Err(e) => return Err(e),
        }
    }
    Ok(have)
}

/// [source] sealed into [target]; returns the SHA-256 of the sealed file. Nothing is left behind when it fails.
pub fn seal(source: &Path, target: &Path, key: &[u8; 32], nonce: &[u8; NONCE], aad: &[u8]) -> Result<Vec<u8>, FileError> {
    let work = || -> Result<Vec<u8>, FileError> {
        let (mut input, mut out) = (File::open(source)?, File::create(target)?);
        let (mut gcm, mut sum) = (Gcm::new(key, nonce, aad), Sha256::new());
        sum.update(nonce);
        out.write_all(nonce)?;
        let mut piece = vec![0u8; PIECE];
        loop {
            let n = fill(&mut input, &mut piece)?;
            let part = &mut piece[..n];
            gcm.stream.apply_keystream(part);
            gcm.hash.update_padded(part);
            gcm.len += n as u64;
            sum.update(&*part);
            out.write_all(part)?;
            if n < PIECE {
                break;
            }
        }
        let tag = gcm.tag();
        sum.update(tag);
        out.write_all(&tag)?;
        out.sync_all()?;
        Ok(sum.finalize().to_vec())
    };
    work().inspect_err(|_| drop(std::fs::remove_file(target)))
}

/// [source] opened into [target] – which stays only if the whole file is what [sha256] and the key say. The caller
/// writes to a temporary name and renames it after this returned.
pub fn open(source: &Path, target: &Path, key: &[u8; 32], sha256: &[u8], aad: &[u8]) -> Result<u64, FileError> {
    let work = || -> Result<u64, FileError> {
        let mut input = File::open(source)?;
        let all = input.metadata()?.len();
        let mut left = all.checked_sub((NONCE + TAG) as u64).ok_or(FileError::Altered)?;
        let mut nonce = [0u8; NONCE];
        input.read_exact(&mut nonce)?;
        let (mut gcm, mut sum) = (Gcm::new(key, &nonce, aad), Sha256::new());
        sum.update(nonce);
        let mut out = File::create(target)?;
        let mut piece = vec![0u8; PIECE];
        while left > 0 {
            let n = left.min(PIECE as u64) as usize;
            let part = &mut piece[..n];
            input.read_exact(part)?;
            sum.update(&*part);
            gcm.hash.update_padded(part);
            gcm.len += n as u64;
            gcm.stream.apply_keystream(part);
            out.write_all(part)?;
            left -= n as u64;
        }
        let mut tag = [0u8; TAG];
        input.read_exact(&mut tag)?;
        sum.update(tag);
        let len = gcm.len;
        let same = gcm.tag().iter().zip(tag).fold(0u8, |d, (a, b)| d | (a ^ b)) == 0;
        if !same || sum.finalize().as_slice() != sha256 {
            return Err(FileError::Altered);
        }
        out.sync_all()?;
        Ok(len)
    };
    work().inspect_err(|_| drop(std::fs::remove_file(target)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use aes_gcm::aead::{Aead, Payload};

    const KEY: [u8; 32] = [7; 32];
    const IV: [u8; 12] = [9; 12];
    const AAD: &[u8] = b"LICHATA1";

    fn folder(name: &str) -> std::path::PathBuf {
        let f = std::env::temp_dir().join(format!("lichat-datei-{}-{name}", std::process::id()));
        std::fs::create_dir_all(&f).unwrap();
        f
    }

    #[test]
    fn same_as_in_memory() {
        let f = folder("gleich");
        for size in [0, 1, 15, 16, 17, PIECE - 1, PIECE, PIECE + 1, 3 * PIECE + 5] {
            let data: Vec<u8> = (0..size).map(|i| (i * 31 % 251) as u8).collect();
            std::fs::write(f.join("a"), &data).unwrap();
            let sum = seal(&f.join("a"), &f.join("b"), &KEY, &IV, AAD).unwrap();
            let sealed = std::fs::read(f.join("b")).unwrap();
            let known = aes_gcm::Aes256Gcm::new(&KEY.into()).encrypt(&IV.into(), Payload { msg: &data, aad: AAD }).unwrap();
            assert_eq!(sealed, [&IV[..], &known].concat(), "{size}");
            assert_eq!(sum, Sha256::digest(&sealed).to_vec());
            assert_eq!(open(&f.join("b"), &f.join("c"), &KEY, &sum, AAD), Ok(size as u64));
            assert_eq!(std::fs::read(f.join("c")).unwrap(), data);
        }
        std::fs::remove_dir_all(f).unwrap();
    }

    #[test]
    fn altered_leaves_nothing() {
        let f = folder("anders");
        std::fs::write(f.join("a"), vec![5u8; PIECE + 100]).unwrap();
        let sum = seal(&f.join("a"), &f.join("b"), &KEY, &IV, AAD).unwrap();
        let good = std::fs::read(f.join("b")).unwrap();
        for at in [0, 12, PIECE + 50, good.len() - 1] {
            let mut bad = good.clone();
            bad[at] ^= 1;
            std::fs::write(f.join("b"), &bad).unwrap();
            // even with the checksum of the altered file the key says no
            for s in [sum.clone(), Sha256::digest(&bad).to_vec()] {
                assert_eq!(open(&f.join("b"), &f.join("c"), &KEY, &s, AAD), Err(FileError::Altered));
                assert!(!f.join("c").exists());
            }
        }
        std::fs::write(f.join("b"), &good[..20]).unwrap();
        assert_eq!(open(&f.join("b"), &f.join("c"), &KEY, &sum, AAD), Err(FileError::Altered));
        std::fs::write(f.join("b"), &good).unwrap();
        assert_eq!(open(&f.join("b"), &f.join("c"), &KEY, &sum, b"anders"), Err(FileError::Altered));
        assert!(matches!(open(&f.join("fehlt"), &f.join("c"), &KEY, &sum, AAD), Err(FileError::Storage(_))));
        std::fs::remove_dir_all(f).unwrap();
    }
}
