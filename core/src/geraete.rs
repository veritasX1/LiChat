//! Whose devices are whose: every account's list of devices, signed by the devices themselves. The server
//! keeps the lists and can neither add to them nor change them; the apps remember per person the last entry they checked
//! ([`Known`]) and take only what follows it without a gap.
//!
//! An entry, all numbers big-endian:
//!   1 version (1) · 4 number (from 1) · 32 hash of the entry before (zeros in the first) · 1 length + the account's name
//!   · 1 count + the devices' signature keys, 32 each, sorted · 32 the signing device · 64 Ed25519 over [`DOMAIN`] + the rest
//! The first is signed by a device it names, every other one by a device the entry before names.

use openmls::prelude::SignatureScheme;
use openmls_rust_crypto::OpenMlsRustCrypto;
use openmls_traits::{crypto::OpenMlsCrypto, signatures::Signer, types::HashType, OpenMlsProvider};

use crate::{same_person, Device, Error};

const DOMAIN: &[u8] = b"LiChat-Geraeteliste-1\n";
const VERSION: u8 = 1;
const KEY: usize = 32;
const SIGNATURE: usize = 64;
/// More devices than anybody has; keeps an entry below 2.5 kB.
pub const DEVICES: usize = 64;
/// More changes than an account sees in its life: what a server may make an app check at once.
pub const ENTRIES: usize = 4096;

fn bad(why: &str) -> Error {
    Error::Malformed(format!("Geräteliste: {why}"))
}

#[derive(Clone, Debug, PartialEq, Eq)]
struct Entry {
    number: u32,
    before: [u8; 32],
    name: Vec<u8>,
    devices: Vec<[u8; KEY]>,
    signer: [u8; KEY],
}

impl Entry {
    fn body(&self) -> Vec<u8> {
        let mut out = vec![VERSION];
        out.extend(self.number.to_be_bytes());
        out.extend(self.before);
        out.push(self.name.len() as u8);
        out.extend(&self.name);
        out.push(self.devices.len() as u8);
        self.devices.iter().for_each(|d| out.extend(d));
        out.extend(self.signer);
        out
    }

    /// Only the one spelling [`Entry::body`] writes is an entry, and its signature must hold.
    fn read(crypto: &OpenMlsRustCrypto, bytes: &[u8]) -> Result<Self, Error> {
        let (body, signature) = bytes.split_at_checked(bytes.len().saturating_sub(SIGNATURE)).ok_or_else(|| bad("zu kurz"))?;
        let mut rest = body;
        let mut take = |n: usize| -> Result<&[u8], Error> {
            let (value, after) = rest.split_at_checked(n).ok_or_else(|| bad("zu kurz"))?;
            rest = after;
            Ok(value)
        };
        if take(1)?[0] != VERSION {
            return Err(bad("unbekannte Fassung"));
        }
        let number = u32::from_be_bytes(take(4)?.try_into().unwrap());
        let before = take(32)?.try_into().unwrap();
        let length = take(1)?[0] as usize;
        let name = take(length)?.to_vec();
        let count = take(1)?[0] as usize;
        let devices: Vec<[u8; KEY]> = take(count * KEY)?.as_chunks().0.to_vec();
        let signer: [u8; KEY] = take(KEY)?.try_into().unwrap();
        if !rest.is_empty() || name.is_empty() || !(1..=DEVICES).contains(&count) || !devices.is_sorted_by(|a, b| a < b) {
            return Err(bad("falsch aufgebaut"));
        }
        crypto.crypto().verify_signature(SignatureScheme::ED25519, &[DOMAIN, body].concat(), &signer, signature)
            .map_err(|_| bad("Unterschrift stimmt nicht"))?;
        Ok(Self { number, before, name, devices, signer })
    }

    /// Over what is signed, not over the signature: the same change signed twice is the same entry.
    fn hash(&self, crypto: &OpenMlsRustCrypto) -> Result<[u8; 32], Error> {
        let hash = crypto.crypto().hash(HashType::Sha2_256, &[DOMAIN, &self.body()].concat()).map_err(crate::mls)?;
        hash.try_into().map_err(|_| bad("Prüfsumme"))
    }
}

/// What an app remembers of a person's list. It stays on the device, sealed with the rest.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Known {
    /// The hash of the first entry: this account, whatever its devices and its server are later.
    pub account: [u8; 32],
    pub number: u32,
    /// The hash of the last entry.
    pub last: [u8; 32],
    pub name: String,
    pub devices: Vec<Vec<u8>>,
}

/// [entries] (oldest first) checked for the person [name]. [known]: what was checked before – entries from there on count,
/// older ones may come along. Without it the entries start at the first, and if [met] names devices of that person the app
/// knows from a conversation, one of them must have signed. A list that is only shorter than what is known changes nothing.
/// [`Error::Contradiction`]: well signed, but not what is known.
pub fn check(name: &str, known: Option<&Known>, entries: &[Vec<u8>], met: &[Vec<u8>]) -> Result<Known, Error> {
    if entries.len() > ENTRIES {
        return Err(bad("zu lang"));
    }
    let crypto = OpenMlsRustCrypto::default();
    let mut now = known.cloned();
    let mut vouched = known.is_some() || met.is_empty();
    for bytes in entries {
        let entry = Entry::read(&crypto, bytes)?;
        let hash = entry.hash(&crypto)?;
        match &now {
            None => {
                if entry.number != 1 || entry.before != [0; 32] || !entry.devices.contains(&entry.signer) {
                    return Err(bad("Anfang fehlt"));
                }
            }
            // another beginning is another account: set up anew, or not hers
            Some(k) if entry.number == 1 && hash != k.account => return Err(Error::Contradiction),
            Some(k) if entry.number < k.number => continue,
            Some(k) if entry.number == k.number => {
                if hash != k.last {
                    return Err(Error::Contradiction);
                }
                continue;
            }
            Some(k) => {
                if entry.number - 1 != k.number {
                    return Err(bad("Lücke"));
                }
                if entry.before != k.last {
                    return Err(Error::Contradiction);
                }
                if !k.devices.iter().any(|d| d[..] == entry.signer) {
                    return Err(bad("von einem fremden Gerät unterschrieben"));
                }
                if !same_person(k.name.as_bytes(), &entry.name) {
                    return Err(bad("anderer Name"));
                }
            }
        }
        vouched |= met.iter().any(|d| d[..] == entry.signer);
        now = Some(Known {
            account: now.map_or(hash, |k| k.account),
            number: entry.number,
            last: hash,
            name: String::from_utf8(entry.name).map_err(|_| bad("Name kein UTF-8"))?,
            devices: entry.devices.iter().map(|d| d.to_vec()).collect(),
        });
    }
    let now = now.ok_or_else(|| bad("leer"))?;
    // Either may be ahead of the other: „erika“ asks for a list that already says „erika@server“, or the other way round.
    if !same_person(name.as_bytes(), now.name.as_bytes()) && !same_person(now.name.as_bytes(), name.as_bytes()) {
        return Err(bad("gehört jemand anderem"));
    }
    if !vouched {
        return Err(Error::Unvouched);
    }
    Ok(now)
}

impl Device {
    /// The next entry of this person's list: exactly [devices] from now on. [known]: the list so far, None starts it.
    pub fn sign_devices(&self, known: Option<&Known>, devices: &[Vec<u8>]) -> Result<Vec<u8>, Error> {
        let mut keys = devices.iter().map(|d| d[..].try_into().map_err(|_| bad("Schlüssel muss 32 Bytes haben"))).collect::<Result<Vec<[u8; KEY]>, _>>()?;
        keys.sort_unstable();
        keys.dedup();
        let signer = self.identity_key().try_into().map_err(|_| bad("Schlüssel muss 32 Bytes haben"))?;
        let entry = Entry {
            number: known.map_or(Some(1), |k| k.number.checked_add(1)).ok_or_else(|| bad("zu lang"))?,
            before: known.map_or([0; 32], |k| k.last),
            name: self.identity().as_bytes().to_vec(),
            devices: keys,
            signer,
        };
        if entry.name.len() > u8::MAX as usize || entry.devices.len() > DEVICES {
            return Err(bad("zu groß"));
        }
        let body = entry.body();
        let signature = self.signer.sign(&[DOMAIN, &body].concat()).map_err(crate::mls)?;
        let bytes = [body, signature].concat();
        check(self.identity(), known, std::slice::from_ref(&bytes), &[])?;      // what others would refuse never leaves here
        Ok(bytes)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn device(name: &str) -> Device {
        Device::new(name).unwrap()
    }

    fn key(d: &Device) -> Vec<u8> {
        d.identity_key()
    }

    /// An entry [by] signs, whatever it says – for what sign_devices refuses.
    fn forged(by: &Device, number: u32, before: [u8; 32], name: &str, devices: &[&Device]) -> Vec<u8> {
        let mut keys: Vec<[u8; KEY]> = devices.iter().map(|d| key(d).try_into().unwrap()).collect();
        keys.sort_unstable();
        let body = Entry { number, before, name: name.into(), devices: keys, signer: key(by).try_into().unwrap() }.body();
        let signature = by.signer.sign(&[DOMAIN, &body].concat()).unwrap();
        [body, signature].concat()
    }

    /// erika's phone starts the list, takes in the laptop, the laptop takes in the tablet
    fn erika() -> (Vec<Device>, Vec<Vec<u8>>, Known) {
        let all: Vec<Device> = (0..3).map(|_| device("erika")).collect();
        let first = all[0].sign_devices(None, &[key(&all[0])]).unwrap();
        let one = check("erika", None, &[first.clone()], &[]).unwrap();
        let second = all[0].sign_devices(Some(&one), &[key(&all[0]), key(&all[1])]).unwrap();
        let two = check("erika", Some(&one), &[second.clone()], &[]).unwrap();
        let third = all[1].sign_devices(Some(&two), &all.iter().map(key).collect::<Vec<_>>()).unwrap();
        let three = check("erika", Some(&two), &[third.clone()], &[]).unwrap();
        (all, vec![first, second, third], three)
    }

    #[test]
    fn a_list_grows_and_everybody_gets_the_same() {
        let (all, entries, last) = erika();
        assert_eq!(check("erika", None, &entries, &[]).unwrap(), last);
        assert_eq!((last.number, last.devices.len()), (3, 3));
        let one = check("erika", None, &entries[..1], &[]).unwrap();
        assert_eq!(one.account, last.account, "the account stays the same");
        assert_eq!(check("erika", Some(&one), &entries, &[]).unwrap(), last, "older ones may come along");
        assert_eq!(check("erika", Some(&last), &entries[..2], &[]).unwrap(), last, "a shorter list changes nothing");
        assert_eq!(check("erika", Some(&last), &[], &[]).unwrap(), last);
        let without = all[2].sign_devices(Some(&last), &[key(&all[1]), key(&all[2])]).unwrap();
        assert_eq!(check("erika", Some(&last), &[without], &[]).unwrap().devices.len(), 2, "signed out");
    }

    #[test]
    fn only_the_accounts_own_devices_change_it() {
        let (all, entries, last) = erika();
        let server = device("erika");
        let refused = |known: Option<&Known>, entry: Vec<u8>| assert!(matches!(check("erika", known, &[entry], &[]), Err(Error::Malformed(_))));
        refused(Some(&last), forged(&server, 4, last.last, "erika", &[&all[0], &server]));
        assert!(server.sign_devices(Some(&last), &[key(&server)]).is_err());
        // a device signed out signs no more
        let without = all[0].sign_devices(Some(&last), &[key(&all[0])]).unwrap();
        let four = check("erika", Some(&last), &[without], &[]).unwrap();
        refused(Some(&four), forged(&all[1], 5, four.last, "erika", &[&all[0], &all[1]]));
        // every single byte counts
        for i in 0..entries[2].len() {
            let mut changed = entries[2].clone();
            changed[i] ^= 1;
            let two = check("erika", None, &entries[..2], &[]).unwrap();
            assert!(check("erika", Some(&two), &[changed], &[]).is_err(), "byte {i}");
            assert!(check("erika", Some(&two), &[entries[2][..i].to_vec()], &[]).is_err(), "cut at {i}");
        }
        // gap, no beginning, first entry by someone it does not name
        let one = check("erika", None, &entries[..1], &[]).unwrap();
        refused(Some(&one), entries[2].clone());
        refused(None, entries[1].clone());
        refused(None, forged(&server, 1, [0; 32], "erika", &[&all[0]]));
        refused(None, forged(&server, 1, [1; 32], "erika", &[&server]));
        assert!(check("erika", None, &[], &[]).is_err());
    }

    #[test]
    fn a_second_story_is_a_contradiction() {
        let (all, entries, last) = erika();
        let two = check("erika", None, &entries[..2], &[]).unwrap();
        let other = all[0].sign_devices(Some(&two), &[key(&all[0])]).unwrap();
        assert_eq!(check("erika", Some(&last), &[other.clone()], &[]), Err(Error::Contradiction));
        let fork = check("erika", Some(&two), &[other], &[]).unwrap();
        let further = all[0].sign_devices(Some(&fork), &[key(&all[0]), key(&all[1])]).unwrap();
        assert_eq!(check("erika", Some(&last), &[further], &[]), Err(Error::Contradiction), "also when it is longer");
        // a whole list of the server's own
        let server = device("erika");
        let own = server.sign_devices(None, &[key(&server), key(&all[0])]).unwrap();
        let next = server.sign_devices(Some(&check("erika", None, &[own.clone()], &[]).unwrap()), &[key(&server)]).unwrap();
        assert_eq!(check("erika", Some(&last), &[own.clone(), next], &[]), Err(Error::Contradiction), "also when it is shorter");
        let one = check("erika", None, &entries[..1], &[]).unwrap();
        assert_eq!(check("erika", Some(&one), &[own], &[]), Err(Error::Contradiction));
    }

    #[test]
    fn the_first_list_needs_a_device_i_know() {
        let (all, entries, last) = erika();
        let server = device("erika");
        let own = server.sign_devices(None, &[key(&server), key(&all[0])]).unwrap();
        assert_eq!(check("erika", None, &[own], &[key(&all[0])]), Err(Error::Unvouched));
        assert_eq!(check("erika", None, &entries, &[key(&all[1])]).unwrap(), last);
        assert_eq!(check("erika", None, &entries, &[key(&all[2])]), Err(Error::Unvouched), "the tablet has signed nothing yet: its own word is needed");
        // once known, others of hers may sign on
        assert!(check("erika", Some(&last), &entries, &[key(&all[2])]).is_ok());
    }

    #[test]
    fn two_first_lists_and_the_way_back() {
        // two devices start at the same moment: whoever has seen one refuses the other, the server's order decides
        let (phone, laptop) = (device("erika"), device("erika"));
        let both = [key(&phone), key(&laptop)];
        let (a, b) = (phone.sign_devices(None, &both).unwrap(), laptop.sign_devices(None, &both).unwrap());
        let known = check("erika", None, &[a.clone()], &[]).unwrap();
        assert_eq!(check("erika", Some(&known), &[b], &[]), Err(Error::Contradiction));
        assert!(laptop.sign_devices(Some(&known), &[key(&laptop)]).is_ok(), "the laptop goes on from the phone's");
        // the only device lost, set up anew: noticed, and taken again once the person says so (nothing known, nobody met)
        let anew = device("erika");
        let list = [anew.sign_devices(None, &[key(&anew)]).unwrap()];
        assert_eq!(check("erika", Some(&known), &list, &both), Err(Error::Contradiction));
        assert_ne!(check("erika", None, &list, &[]).unwrap().account, known.account);
    }

    #[test]
    fn a_device_signed_out_forks_from_before() {
        let (all, entries, last) = erika();
        let out = all[0].sign_devices(Some(&last), &[key(&all[0]), key(&all[1])]).unwrap();
        // the tablet goes on from the entry that still names it, and the server shows that to one contact only
        let fork = all[2].sign_devices(Some(&last), &[key(&all[2])]).unwrap();
        let (right, wrong) = (check("erika", Some(&last), &[out.clone()], &[]).unwrap(), check("erika", Some(&last), &[fork.clone()], &[]).unwrap());
        assert_eq!(check("erika", Some(&right), &[fork], &[]), Err(Error::Contradiction));
        assert_eq!(check("erika", Some(&wrong), &[out.clone()], &[]), Err(Error::Contradiction), "it shows as soon as erika's own word arrives");
        // a server set back to an older copy gets the missing ones again: nobody notices
        assert_eq!(check("erika", Some(&right), &entries[..2], &[]).unwrap(), right);
        assert_eq!(check("erika", Some(&right), &[entries, vec![out]].concat(), &[]).unwrap(), right);
    }

    #[test]
    fn names() {
        let (all, entries, last) = erika();
        assert!(check("bernd", None, &entries, &[]).is_err());
        let bernd = device("bernd");
        assert!(check("erika", None, &[bernd.sign_devices(None, &[key(&bernd)]).unwrap()], &[]).is_err());
        assert!(check("erika", Some(&last), &[forged(&all[0], 4, last.last, "bernd", &[&all[0]])], &[]).is_err());
        // the address comes behind the name (8cfc426b), and stays
        let moved = check("erika", Some(&last), &[forged(&all[0], 4, last.last, "erika@a.example", &[&all[0]])], &[]).unwrap();
        assert_eq!(moved.account, last.account);
        assert!(check("erika@a.example", Some(&last), &[], &[]).is_ok());
        assert!(check("erika@b.example", Some(&moved), &[], &[]).is_err());
        assert!(check("erika", Some(&moved), &[forged(&all[0], 5, moved.last, "erika", &[&all[0]])], &[]).is_err());
    }

    #[test]
    fn sizes() {
        let erika = device("erika");
        let many: Vec<Vec<u8>> = (0..DEVICES as u8 - 1).map(|i| vec![i; KEY]).chain([key(&erika)]).collect();
        let entry = erika.sign_devices(None, &many).unwrap();
        assert!(entry.len() < 2500);
        assert!(erika.sign_devices(None, &[many, vec![vec![200; KEY]]].concat()).is_err());
        assert!(erika.sign_devices(None, &[vec![0; 31], key(&erika)]).is_err());
        assert!(check("erika", None, &vec![entry; ENTRIES + 1], &[]).is_err());
    }
}
