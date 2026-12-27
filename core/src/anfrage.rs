//! Asking somebody on another server whether one may write (8cfc426b, docs/SERVERVERBUND.md): a small packet only that person can
//! open. HPKE (RFC 9180) with a key of the person, not of a device; bound to the address it is for. The servers see its size, which
//! is always the same, and not who asks. What is in it is the apps' business (JSON).

use openmls_rust_crypto::OpenMlsRustCrypto;
use openmls_traits::{
    crypto::OpenMlsCrypto,
    random::OpenMlsRand,
    types::{HpkeAeadType, HpkeCiphertext, HpkeConfig, HpkeKdfType, HpkeKemType},
    OpenMlsProvider,
};

use crate::Error;

const HPKE: HpkeConfig = HpkeConfig(HpkeKemType::DhKem25519, HpkeKdfType::HkdfSha256, HpkeAeadType::AesGcm128);
const DOMAIN: &[u8] = b"LiChat-Anfrage-1\n";
const KEM: usize = 32;
const TAG: usize = 16;
/// Room for what is inside, its length (two bytes) included.
pub const INSIDE: usize = 1024;
/// Every request is this long.
pub const SEALED: usize = KEM + INSIDE + TAG;

fn bad(why: &str) -> Error {
    Error::Malformed(format!("Anfrage: {why}"))
}

fn info(to: &str) -> Vec<u8> {
    [DOMAIN, to.as_bytes()].concat()
}

/// A new pair: (private, public), 32 bytes each.
pub fn new_key() -> Result<(Vec<u8>, Vec<u8>), Error> {
    let provider = OpenMlsRustCrypto::default();
    let seed = provider.rand().random_vec(32).map_err(|e| bad(&format!("{e:?}")))?;
    let pair = provider.crypto().derive_hpke_keypair(HPKE, &seed).map_err(|e| bad(&format!("{e:?}")))?;
    Ok((pair.private.to_vec(), pair.public))
}

/// [`plain`] for the person at the address [`to`], whose public key this is.
pub fn seal(public: &[u8], to: &str, plain: &[u8]) -> Result<Vec<u8>, Error> {
    if public.len() != KEM || plain.len() > INSIDE - 2 {
        return Err(bad("passt nicht"));
    }
    let mut inside = (plain.len() as u16).to_be_bytes().to_vec();
    inside.extend(plain);
    inside.resize(INSIDE, 0);
    let out = OpenMlsRustCrypto::default().crypto().hpke_seal(HPKE, public, &info(to), &[], &inside).map_err(|e| bad(&format!("{e:?}")))?;
    Ok([out.kem_output.as_slice(), out.ciphertext.as_slice()].concat())
}

pub fn open(private: &[u8], to: &str, sealed: &[u8]) -> Result<Vec<u8>, Error> {
    if private.len() != KEM || sealed.len() != SEALED {
        return Err(bad("passt nicht"));
    }
    let input = HpkeCiphertext { kem_output: sealed[..KEM].to_vec().into(), ciphertext: sealed[KEM..].to_vec().into() };
    let inside = OpenMlsRustCrypto::default().crypto().hpke_open(HPKE, &input, private, &info(to), &[]).map_err(|_| bad("nicht zu öffnen"))?;
    let length = u16::from_be_bytes([inside[0], inside[1]]) as usize;
    let (plain, rest) = inside[2..].split_at_checked(length).ok_or_else(|| bad("Länge"))?;
    if rest.iter().any(|b| *b != 0) {
        return Err(bad("Rest"));
    }
    Ok(plain.to_vec())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_for_whom_it_is() {
        let ((private, public), (other, _)) = (new_key().unwrap(), new_key().unwrap());
        for plain in [&b""[..], b"{}", &[7; INSIDE - 2]] {
            let sealed = seal(&public, "erika@a.example", plain).unwrap();
            assert_eq!(sealed.len(), SEALED);
            assert_eq!(open(&private, "erika@a.example", &sealed).unwrap(), plain);
            assert!(open(&private, "max@a.example", &sealed).is_err());
            assert!(open(&other, "erika@a.example", &sealed).is_err());
            for place in [0, KEM, SEALED - 1] {
                let mut changed = sealed.clone();
                changed[place] ^= 1;
                assert!(open(&private, "erika@a.example", &changed).is_err());
            }
            assert!(open(&private, "erika@a.example", &sealed[1..]).is_err());
        }
        assert_ne!(seal(&public, "x", b"1").unwrap(), seal(&public, "x", b"1").unwrap());
        assert!(seal(&public, "x", &[0; INSIDE - 1]).is_err());
        assert!(seal(&public[1..], "x", b"").is_err());
        assert!(open(&[], "x", &[0; SEALED]).is_err());
        assert!(seal(&[0; 32], "x", b"").is_err());          // a point that gives everybody the same secret
    }
}
