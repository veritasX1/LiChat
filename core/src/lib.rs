//! LiChat core: the end-to-end encryption every LiChat app shares (Android via uniffi, Ubuntu and lichat-cli via pyo3).
//!
//! MLS (RFC 9420) with OpenMLS. One [`Device`] holds its identity (signature key), a supply of key packages for others
//! to start conversations with it, and its conversations (MLS groups). Everything that leaves the device is opaque
//! bytes for the server's mailbox: welcomes, commits and application messages. The server never sees a plaintext, a
//! group name or who sent what (docs/ARCHITEKTUR.md).
//!
//! The whole state is sealed with the device's key and kept on the device ([`Device::save`] / [`Device::load`]).

#[cfg(feature = "ton")]
pub mod ton;
#[cfg(feature = "ton")]
pub mod koppler;
#[cfg(feature = "ton")]
pub mod licht;
#[cfg(feature = "ton")]
pub mod morseton;
pub mod anfrage;
pub mod datei;
pub mod geraete;
pub mod mesh;
pub mod rollen;
pub mod rundruf;
pub mod sicherung;
#[cfg(feature = "python")]
mod python;
#[cfg(feature = "mobile")]
mod mobile;
#[cfg(feature = "mobile")]
uniffi::setup_scaffolding!();

use std::collections::HashMap;

use openmls::prelude::{tls_codec::*, *};
use openmls_basic_credential::SignatureKeyPair;
use openmls_rust_crypto::OpenMlsRustCrypto;
use openmls_traits::{crypto::OpenMlsCrypto, types::HashType, OpenMlsProvider};

/// X25519, AES-128-GCM, SHA-256, Ed25519 – the MLS default, available on every device.
pub const CIPHERSUITE: Ciphersuite = Ciphersuite::MLS_128_DHKEMX25519_AES128GCM_SHA256_Ed25519;

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    /// Bytes that are no MLS message / key package / welcome of ours.
    Malformed(String),
    /// A key package whose signature or lifetime does not hold.
    InvalidKeyPackage(String),
    /// A conversation this device does not know (or was removed from).
    UnknownConversation,
    /// MLS refused (wrong epoch, wrong key, replay …).
    Mls(String),
    /// A change that is valid MLS, but not taken over here: another name for a member (whose), or nobody's invitation ("").
    Rejected(String),
    /// A change its author ([rollen]: the roles in that group) may not make; whose.
    NotAllowed(String),
    /// A list of devices (geraete.rs) that is well signed, but tells another story than the one known.
    Contradiction,
    /// A first list of devices none of the devices known from a conversation has signed.
    Unvouched,
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{self:?}")
    }
}

impl std::error::Error for Error {}

fn mls<E: std::fmt::Debug>(error: E) -> Error {
    Error::Mls(format!("{error:?}"))
}

/// The sealed state file starts with this; the rest: 12 bytes nonce, AES-256-GCM ciphertext + tag (magic = additional data).
pub const STATE_MAGIC: &[u8] = b"LICHAT1";

fn put(out: &mut Vec<u8>, bytes: &[u8]) {
    out.extend_from_slice(&(bytes.len() as u32).to_be_bytes());
    out.extend_from_slice(bytes);
}

fn take<'a>(input: &mut &'a [u8]) -> Result<&'a [u8], Error> {
    let bad = || Error::Malformed("Zustand beschädigt".into());
    if input.len() < 4 {
        return Err(bad());
    }
    let length = u32::from_be_bytes(input[..4].try_into().unwrap()) as usize;
    if input.len() < 4 + length {
        return Err(bad());
    }
    let (value, rest) = input[4..].split_at(length);
    *input = rest;
    Ok(value)
}

/// What arrived from the mailbox, after decryption.
#[derive(Debug, PartialEq, Eq)]
pub enum Received {
    /// A text (or any payload) in a conversation, with the sender's identity as MLS proved it.
    /// [key]: the very device – the name alone could be claimed for one that is not that person's (geraete.rs). Empty when
    /// it is no longer in the conversation.
    Message { conversation: Vec<u8>, sender: String, key: Vec<u8>, payload: Vec<u8> },
    /// Someone ([by], the device [key]) changed the conversation's keys or members; the app compares the members (Michelle 31ec7628).
    Changed { conversation: Vec<u8>, by: String, key: Vec<u8> },
    /// This device was removed from the conversation (test plan S2): it is forgotten here, nothing more can be read.
    Removed { conversation: Vec<u8>, by: String },
}

/// A new conversation: the bytes for the other devices' mailboxes.
pub struct Started {
    pub conversation: Vec<u8>,
    /// For the invited devices: they join with [`Device::join`].
    pub welcome: Vec<u8>,
}

/// Whose turn it is to change a group (5f2fec5e): the server keeps, per list and epoch, the first change it was given.
/// It learns neither the group's members nor its keys: the list's name is a hash, the access comes from the epoch's
/// secrets. Whoever was removed does not know the next one.
pub struct Turn {
    pub list: Vec<u8>,
    pub epoch: u64,
    /// Proves that this device is in the conversation, in this epoch.
    pub access: Vec<u8>,
    /// SHA-256 of the next epoch's access – only while a change is prepared.
    pub next: Option<Vec<u8>>,
}

/// „erika“ may become „erika@chat.example.org“, nothing else.
fn same_person(before: &[u8], after: &[u8]) -> bool {
    before == after || (!before.contains(&b'@') && after.strip_prefix(before).and_then(|rest| rest.strip_prefix(b"@")).is_some_and(|server| {
        !server.is_empty() && server.iter().all(|b| matches!(b, b'a'..=b'z' | b'0'..=b'9' | b'.' | b'-' | b':'))
    }))
}

/// The name in a credential.
fn raw_name(credential: &Credential) -> Option<String> {
    String::from_utf8(BasicCredential::try_from(credential.clone()).ok()?.identity().to_vec()).ok()
}

/// What stands behind the @: a host name in small letters, no port, no path.
fn is_address(text: &str) -> bool {
    text.len() <= 253 && text.contains('.') && text.split('.').all(|part| {
        (1..=63).contains(&part.len()) && !part.starts_with('-') && !part.ends_with('-') && part.bytes().all(|b| matches!(b, b'a'..=b'z' | b'0'..=b'9' | b'-'))
    })
}

/// [`Device::home`]: „erika@home“ is „erika“ to the app, everybody else keeps the whole address. The one place that translates.
fn shown(home: Option<&str>, name: &str) -> String {
    home.and_then(|home| name.strip_suffix(home)?.strip_suffix('@')).filter(|short| !short.is_empty() && !short.contains('@')).unwrap_or(name).to_string()
}

/// What stands behind the @ of a name in a credential; None for a short one.
fn address_of(name: &str) -> Option<&str> {
    name.split_once('@').map(|(_, address)| address)
}

/// „erika“ or „erika@host“ – the only two forms.
fn is_name(name: &str) -> bool {
    match name.split_once('@') {
        Some((short, address)) => !short.is_empty() && is_address(address),
        None => !name.is_empty(),
    }
}

/// Short names beside another server's address: „erika“ could be the one from here or from there. Never allowed – all have to take
/// their address first. A short name counts as one of [home], as far as that is known.
fn mixed(home: Option<&str>, names: &[String]) -> bool {
    let mut addresses: Vec<&str> = names.iter().filter_map(|n| address_of(n)).chain(home).collect();
    addresses.sort();
    addresses.dedup();
    addresses.len() > 1 && names.iter().any(|n| address_of(n).is_none())
}

/// In a leaf's capabilities: „this app knows addresses, and which one is its own server's“ (8cfc426b). From the range for private
/// use, signed with the leaf; an older LiChat passes over it, as MLS wants it for what it does not know.
const KNOWS_ADDRESSES: ExtensionType = ExtensionType::Unknown(0xF1AD);

fn knows(leaf: &LeafNode) -> bool {
    leaf.capabilities().extensions().contains(&KNOWS_ADDRESSES)
}

pub struct Device {
    /// The address behind the names of my own server (8cfc426b), once it has told one.
    home: Option<String>,
    provider: OpenMlsRustCrypto,
    signer: SignatureKeyPair,
    credential: CredentialWithKey,
    identity: String,
    conversations: HashMap<Vec<u8>, MlsGroup>,
    /// The signature key of whoever let this device in last ([`Device::join`]); not kept.
    inviter: Vec<u8>,
    not_followed: Vec<u8>,
}

impl Device {
    /// A new device for the user [identity] (the LiChat user name): a fresh signature key, nothing else.
    pub fn new(identity: &str) -> Result<Self, Error> {
        let provider = OpenMlsRustCrypto::default();
        let signer = SignatureKeyPair::new(CIPHERSUITE.signature_algorithm()).map_err(mls)?;
        signer.store(provider.storage()).map_err(mls)?;
        let credential = CredentialWithKey {
            credential: BasicCredential::new(identity.as_bytes().to_vec()).into(),
            signature_key: signer.to_public_vec().into(),
        };
        Ok(Self { home: None, provider, signer, credential, identity: identity.to_string(), conversations: HashMap::new(), inviter: Vec::new(), not_followed: Vec::new() })
    }

    pub fn identity(&self) -> &str {
        &self.identity
    }

    /// My server's address. It stands behind my name for people on other servers and is fixed once set: another one would make
    /// other people of everybody who is in a conversation with it.
    pub fn set_home(&mut self, address: &str) -> Result<(), Error> {
        if !is_address(address) || self.home.as_deref().is_some_and(|home| home != address) {
            return Err(Error::Malformed("Adresse".into()));
        }
        self.home = Some(address.into());
        Ok(())
    }

    pub fn home(&self) -> Option<&str> {
        self.home.as_deref()
    }

    /// The credential with the whole address, for conversations with other servers.
    fn addressed(&self) -> Result<CredentialWithKey, Error> {
        let home = self.home.as_deref().ok_or_else(|| Error::Malformed("noch keine Adresse".into()))?;
        let name = if self.identity.contains('@') { self.identity.clone() } else { format!("{}@{home}", self.identity) };
        Ok(CredentialWithKey { credential: BasicCredential::new(name.into_bytes()).into(), signature_key: self.signer.to_public_vec().into() })
    }

    /// What this device's leaves say it can do.
    fn abilities(&self, also: &[ExtensionType]) -> Capabilities {
        let mine = self.home.iter().map(|_| KNOWS_ADDRESSES).chain([rollen::ROLES]);
        Capabilities::new(None, None, Some(&also.iter().copied().chain(mine).collect::<Vec<_>>()), None, None)
    }

    /// The devices in a conversation whose own leaf says that they know addresses. One from before says it in a message only.
    pub fn knowing_addresses(&self, conversation: &[u8]) -> Result<Vec<Vec<u8>>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        Ok(group.treesync().full_leaves().filter(|(_, leaf)| knows(leaf)).map(|(_, leaf)| leaf.signature_key().as_slice().to_vec()).collect())
    }

    /// Whether the device a claimed key package belongs to knows addresses: only then it can come into a conversation that has them.
    pub fn key_package_knows_addresses(bytes: &[u8]) -> Result<bool, Error> {
        let incoming = KeyPackageIn::tls_deserialize_exact(bytes).map_err(|e| Error::Malformed(format!("{e:?}")))?;
        let package = incoming.validate(OpenMlsRustCrypto::default().crypto(), ProtocolVersion::Mls10).map_err(|e| Error::InvalidKeyPackage(format!("{e:?}")))?;
        Ok(knows(package.leaf_node()))
    }

    /// The devices in a conversation that still have the short name there. Nobody from another server may come in before all
    /// of them have taken their address ([`Device::take_address`]): „erika“ is somebody else elsewhere.
    pub fn without_address(&self, conversation: &[u8]) -> Result<Vec<Vec<u8>>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        Ok(group.members().filter(|m| !raw_name(&m.credential).is_some_and(|n| n.contains('@'))).map(|m| m.signature_key).collect())
    }

    /// The public signature key – what the directory publishes and what the safety code is made from.
    pub fn identity_key(&self) -> Vec<u8> {
        self.signer.to_public_vec()
    }

    /// [count] key packages for the server's supply (each can start one conversation with this device).
    pub fn key_packages(&self, count: usize) -> Result<Vec<Vec<u8>>, Error> {
        self.packages(count, &self.credential)
    }

    /// The same with the whole address, for people on other servers.
    pub fn key_packages_for_others(&self, count: usize) -> Result<Vec<Vec<u8>>, Error> {
        self.packages(count, &self.addressed()?)
    }

    fn packages(&self, count: usize, credential: &CredentialWithKey) -> Result<Vec<Vec<u8>>, Error> {
        (0..count)
            .map(|_| {
                let bundle = KeyPackage::builder()
                    .leaf_node_capabilities(self.abilities(&[]))
                    .build(CIPHERSUITE, &self.provider, &self.signer, credential.clone())
                    .map_err(mls)?;
                bundle.key_package().tls_serialize_detached().map_err(mls)
            })
            .collect()
    }

    /// The „letzte Reserve“ (server: PUT /v1/key-packages/last-resort): a key package that stays usable after a
    /// conversation was started with it, so a device is reachable even when someone emptied its supply.
    pub fn last_resort_key_package(&self) -> Result<Vec<u8>, Error> {
        self.reserve(&self.credential)
    }

    /// The same with the whole address, for people on other servers.
    pub fn last_resort_key_package_for_others(&self) -> Result<Vec<u8>, Error> {
        self.reserve(&self.addressed()?)
    }

    fn reserve(&self, credential: &CredentialWithKey) -> Result<Vec<u8>, Error> {
        // The leaf has to name the extension it carries, or every validation refuses it („UnsupportedExtension“).
        let capabilities = self.abilities(&[ExtensionType::LastResort]);
        let bundle = KeyPackage::builder()
            .leaf_node_capabilities(capabilities)
            .mark_as_last_resort()
            .build(CIPHERSUITE, &self.provider, &self.signer, credential.clone())
            .map_err(mls)?;
        bundle.key_package().tls_serialize_detached().map_err(mls)
    }

    /// [body] and this device's signature under it, for a group's messages as sound (koppler.rs).
    pub fn sound_sign(&self, conversation: &[u8], epoch: u64, counter: u16, body: &[u8]) -> Result<Vec<u8>, Error> {
        use openmls_traits::signatures::Signer;
        let signature = self.signer.sign(&koppler::signed(conversation, epoch, &self.identity_key(), counter, body)).map_err(|e| Error::Malformed(format!("{e:?}")))?;
        Ok([body, &signature].concat())
    }

    /// Whose a claimed key package is: (user name, public signature key) after checking its signature. The app compares
    /// both with the directory (GET /v1/users/<name>) – the server cannot hand out a key package of a device of its own.
    pub fn key_package_owner(bytes: &[u8]) -> Result<(String, Vec<u8>), Error> {
        let provider = OpenMlsRustCrypto::default();
        let incoming = KeyPackageIn::tls_deserialize_exact(bytes).map_err(|e| Error::Malformed(format!("{e:?}")))?;
        let package = incoming
            .validate(provider.crypto(), ProtocolVersion::Mls10)
            .map_err(|e| Error::InvalidKeyPackage(format!("{e:?}")))?;
        let leaf = package.leaf_node();
        let credential = BasicCredential::try_from(leaf.credential().clone()).map_err(|e| Error::Malformed(format!("{e:?}")))?;
        let identity = String::from_utf8(credential.identity().to_vec()).map_err(|_| Error::Malformed("Name kein UTF-8".into()))?;
        Ok((identity, leaf.signature_key().as_slice().to_vec()))
    }

    /// Messages that crossed a change of the group (someone sent while someone else added a member) stay readable for
    /// a few epochs – else they are lost (Michelle 09.10.). Small on purpose: older keys are not kept.
    const PAST_EPOCHS: usize = 3;

    fn create_config(&self) -> MlsGroupCreateConfig {
        MlsGroupCreateConfig::builder().ciphersuite(CIPHERSUITE).capabilities(self.abilities(&[])).use_ratchet_tree_extension(true)
            .max_past_epochs(Self::PAST_EPOCHS).build()
    }

    fn join_config() -> MlsGroupJoinConfig {
        MlsGroupJoinConfig::builder().use_ratchet_tree_extension(true).max_past_epochs(Self::PAST_EPOCHS).build()
    }

    /// Signature and lifetime of a claimed key package, and the name in it.
    fn check_package(&self, bytes: &[u8]) -> Result<(KeyPackage, String), Error> {
        let incoming = KeyPackageIn::tls_deserialize_exact(bytes).map_err(|e| Error::Malformed(format!("{e:?}")))?;
        let package = incoming.validate(self.provider.crypto(), ProtocolVersion::Mls10).map_err(|e| Error::InvalidKeyPackage(format!("{e:?}")))?;
        let name = raw_name(package.leaf_node().credential()).filter(|n| is_name(n)).ok_or_else(|| Error::InvalidKeyPackage("Name".into()))?;
        Ok((package, name))
    }

    /// Key packages from my own server: nobody with another server's address among them.
    fn from_here(&self, key_packages: &[Vec<u8>]) -> Result<Vec<KeyPackage>, Error> {
        key_packages.iter().map(|bytes| {
            let (package, name) = self.check_package(bytes)?;
            match address_of(&name) {
                Some(address) if self.home.as_deref() != Some(address) => Err(Error::InvalidKeyPackage(format!("fremde Adresse {address}"))),
                _ => Ok(package),
            }
        }).collect()
    }

    /// Key packages with whom each was asked for, „name@server“: exactly that has to stand in it. What another server hands out
    /// under a short name, or under a name of my server, does not get in.
    fn as_asked(&self, key_packages: &[(String, Vec<u8>)]) -> Result<Vec<KeyPackage>, Error> {
        key_packages.iter().map(|(asked, bytes)| {
            let (package, name) = self.check_package(bytes)?;
            if address_of(asked).is_none() || *asked != name {
                return Err(Error::InvalidKeyPackage(format!("gehört nicht zu {asked}")));
            }
            Ok(package)
        }).collect()
    }

    /// Starts a conversation with the devices whose key packages were claimed from my server. Every key package is
    /// checked (signature, lifetime) first – a server cannot slip in a key of its own without failing here.
    pub fn start_conversation(&mut self, key_packages: &[Vec<u8>]) -> Result<Started, Error> {
        let checked = self.from_here(key_packages)?;
        self.begin(&checked, self.credential.clone())
    }

    /// The same with people on other servers, each key package with the whole address it was asked for: everybody is in it with
    /// the whole address from the start, this device too.
    pub fn start_conversation_with_others(&mut self, key_packages: &[(String, Vec<u8>)]) -> Result<Started, Error> {
        let checked = self.as_asked(key_packages)?;
        self.begin(&checked, self.addressed()?)
    }

    fn begin(&mut self, checked: &[KeyPackage], credential: CredentialWithKey) -> Result<Started, Error> {
        let names: Vec<_> = checked.iter().map(|p| p.leaf_node().credential()).chain([&credential.credential]).filter_map(raw_name).collect();
        self.unmixed(&names)?;
        let mut group = MlsGroup::new(&self.provider, &self.signer, &self.create_config(), credential).map_err(mls)?;
        let (_commit, welcome, _info) = group.add_members(&self.provider, &self.signer, checked).map_err(mls)?;
        group.merge_pending_commit(&self.provider).map_err(mls)?;
        let conversation = group.group_id().as_slice().to_vec();
        let welcome = welcome.tls_serialize_detached().map_err(mls)?;
        self.conversations.insert(conversation.clone(), group);
        Ok(Started { conversation, welcome })
    }

    /// Joins the conversation a welcome invites this device to. An invitation that is refused changes nothing.
    pub fn join(&mut self, welcome: &[u8]) -> Result<Vec<u8>, Error> {
        let before = self.provider.storage().values.read().map_err(mls)?.clone();
        let held: Vec<Vec<u8>> = self.conversations.keys().cloned().collect();
        self.follow(welcome).inspect_err(|_| {
            if let Ok(mut values) = self.provider.storage().values.write() {
                *values = before;
            }
            for id in held.iter().filter(|id| !self.conversations.contains_key(*id)).collect::<Vec<_>>() {
                if let Ok(Some(group)) = MlsGroup::load(self.provider.storage(), &GroupId::from_slice(id)) {
                    self.conversations.insert(id.clone(), group);
                }
            }
        })
    }

    fn follow(&mut self, welcome: &[u8]) -> Result<Vec<u8>, Error> {
        let message = MlsMessageIn::tls_deserialize_exact(welcome).map_err(|e| Error::Malformed(format!("{e:?}")))?;
        let MlsMessageBodyIn::Welcome(welcome) = message.extract() else {
            return Err(Error::Malformed("kein Welcome".into()));
        };
        let processed = ProcessedWelcome::new_from_welcome(&self.provider, &Self::join_config(), welcome).map_err(mls)?;
        let id = processed.unverified_group_info().group_id().as_slice().to_vec();
        // Taken in again into a conversation this device already holds (Michelle 02.11.: its state had split off after two
        // devices committed at once – everything after it was unreadable, and „GroupAlreadyExists“ kept the repair out).
        // Allowed only forward (a newer epoch: no replayed old welcome turns the clock back) and only from someone who was
        // already in it (the server cannot hand this device a group of its own under a known conversation).
        // … and nothing in it that this person could not have changed (rollen.rs).
        let mut earlier: Option<rollen::Earlier> = None;
        if let Some(old) = self.conversations.get_mut(&id) {
            if processed.unverified_group_info().epoch() <= old.epoch() {
                return Err(Error::Mls("GroupAlreadyExists".into()));
            }
            earlier = Some(rollen::Earlier::of(old));
            old.delete(self.provider.storage()).map_err(mls)?;
            self.conversations.remove(&id);
        }
        let staged = processed.into_staged_welcome(&self.provider, None).map_err(mls)?;
        let sender = staged.welcome_sender().map_err(mls)?.signature_key().as_slice().to_vec();
        if earlier.as_ref().is_some_and(|was| was.person(&sender).is_none()) {
            return Err(Error::Mls("Wiederaufnahme von jemandem, der nicht im Gespräch war".into()));
        }
        let group = staged.into_group(&self.provider).map_err(mls)?;
        // Whoever invited me by my whole address may be from anywhere: then everybody has to say where they are from.
        let names = group.members().map(|m| raw_name(&m.credential).filter(|n| is_name(n))).collect::<Option<Vec<_>>>().ok_or_else(|| Error::Malformed("Name".into()))?;
        let from_anywhere = group.own_leaf().and_then(|l| raw_name(l.credential())).is_some_and(|n| address_of(&n).is_some());
        if from_anywhere && names.iter().any(|n| address_of(n).is_none()) {
            return Err(Error::Malformed("kurzer Name in einer Einladung an die ganze Adresse".into()));
        }
        self.unmixed(&names)?;
        if !rollen::sound(&group, self.home.as_deref()) {
            return Err(Error::Malformed("Rollen".into()));
        }
        if let Some(who) = earlier.filter(|was| !was.follows(&group, &sender)).and_then(|was| was.person(&sender)) {
            self.not_followed = id;
            return Err(Error::NotAllowed(shown(self.home.as_deref(), &who)));
        }
        let conversation = group.group_id().as_slice().to_vec();
        self.conversations.insert(conversation.clone(), group);
        self.inviter = sender;
        Ok(conversation)
    }

    /// Whose device let this one in with the last [`Device::join`] (signature key).
    pub fn inviter(&self) -> Vec<u8> {
        self.inviter.clone()
    }

    /// The conversation the last [`Device::join`] that said [`Error::NotAllowed`] was about: it stays as it was, an administrator can take me in again.
    pub fn not_followed(&self) -> Vec<u8> {
        self.not_followed.clone()
    }

    /// Encrypts [payload] for everyone in the conversation.
    pub fn encrypt(&mut self, conversation: &[u8], payload: &[u8]) -> Result<Vec<u8>, Error> {
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        group.create_message(&self.provider, &self.signer, payload).map_err(mls)?.tls_serialize_detached().map_err(mls)
    }

    // Changing the group (5f2fec5e): each of the next five only prepares the change. The device keeps its state until the
    // server's list said whose turn it is – then [`Device::accept`], or [`Device::withdraw`] and the other's change first.
    // Before, every device took its own change over at once: two at the same moment, and the group had split for good.

    /// New keys for this device in the conversation (forward secrecy / healing after a compromise). The returned commit
    /// goes to every other device of the conversation once it is accepted.
    pub fn update_keys(&mut self, conversation: &[u8]) -> Result<Vec<u8>, Error> {
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let bundle = group.self_update(&self.provider, &self.signer, Default::default()).map_err(mls)?;
        let commit = bundle.commit().tls_serialize_detached().map_err(mls)?;
        self.permitted(conversation, commit)
    }

    /// The same, and from now on this device has its whole address there. Only once every app in it knows addresses – an older
    /// one would take „erika@…“ for somebody new.
    pub fn take_address(&mut self, conversation: &[u8]) -> Result<Vec<u8>, Error> {
        let parameters = LeafNodeParameters::builder().with_credential_with_key(self.addressed()?).with_capabilities(self.abilities(&[])).build();
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let bundle = group.self_update(&self.provider, &self.signer, parameters).map_err(mls)?;
        let commit = bundle.commit().tls_serialize_detached().map_err(mls)?;
        self.permitted(conversation, commit)
    }

    /// Adds devices whose key packages were claimed from my server (and checked against the directory by the app): the commit goes
    /// to everyone already in the conversation, the welcome to the new devices (card d45b319a).
    pub fn add_members(&mut self, conversation: &[u8], key_packages: &[Vec<u8>]) -> Result<Started, Error> {
        let checked = self.from_here(key_packages)?;
        self.take_in(conversation, &checked)
    }

    /// The same with people on other servers, each key package with the whole address it was asked for. Only once nobody in the
    /// conversation has a short name any more.
    pub fn add_others(&mut self, conversation: &[u8], key_packages: &[(String, Vec<u8>)]) -> Result<Started, Error> {
        let checked = self.as_asked(key_packages)?;
        self.take_in(conversation, &checked)
    }

    fn take_in(&mut self, conversation: &[u8], checked: &[KeyPackage]) -> Result<Started, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        let new = checked.iter().filter_map(|p| raw_name(p.leaf_node().credential()));
        self.unmixed(&group.members().filter_map(|m| raw_name(&m.credential)).chain(new).collect::<Vec<_>>())?;
        self.let_in(conversation, checked)
    }

    fn unmixed(&self, names: &[String]) -> Result<(), Error> {
        if mixed(self.home.as_deref(), names) { Err(Error::Malformed("kurze Namen neben fremden Adressen".into())) } else { Ok(()) }
    }

    /// Takes these devices (by signature key) out and fresh key packages of the same devices in – one commit (Michelle
    /// 02.11.: a device whose state split off reads nothing until someone does this). Only the named devices: one that is
    /// fine and still runs an older core would refuse the welcome. The commit goes to everyone else, the welcome to the
    /// devices; their stale group is replaced on join. Nobody sees „removed“ in between.
    pub fn take_in_again(&mut self, conversation: &[u8], signature_keys: &[Vec<u8>], key_packages: &[Vec<u8>]) -> Result<Started, Error> {
        let (mut checked, mut names) = (Vec::new(), Vec::new());
        for bytes in key_packages {
            let (package, name) = self.check_package(bytes)?;
            // the same person as before, to me
            let before = self.identities(conversation)?.into_iter().find(|(_, key)| key.as_slice() == package.leaf_node().signature_key().as_slice());
            if before.is_some_and(|(was, _)| was != shown(self.home.as_deref(), &name)) {
                return Err(Error::InvalidKeyPackage("anderer Name".into()));
            }
            names.push(name);
            if !signature_keys.iter().any(|k| k.as_slice() == package.leaf_node().signature_key().as_slice()) {
                return Err(Error::InvalidKeyPackage("Key-Package eines anderen Geräts".into()));
            }
            checked.push(package);
        }
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let own = group.own_leaf_index();
        let leaves: Vec<LeafNodeIndex> = group
            .members()
            .filter(|m| m.index != own && signature_keys.iter().any(|k| *k == m.signature_key))
            .map(|m| m.index)
            .collect();
        if leaves.is_empty() || checked.is_empty() {
            return Err(Error::Malformed("kein solches Gerät im Gespräch".into()));
        }
        names.extend(group.members().filter(|m| !leaves.contains(&m.index)).filter_map(|m| raw_name(&m.credential)));
        if mixed(self.home.as_deref(), &names) {
            return Err(Error::Malformed("kurze Namen neben fremden Adressen".into()));
        }
        self.swap(conversation, &leaves, &checked, &[])
    }

    /// Removes these people (every device of theirs) from the conversation; the commit goes to everyone who was in it,
    /// the removed devices included – they learn it and can read nothing that follows.
    pub fn remove_members(&mut self, conversation: &[u8], identities: &[String]) -> Result<Vec<u8>, Error> {
        let home = self.home.as_deref();
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let own = group.own_leaf_index();
        let leaves: Vec<LeafNodeIndex> = group
            .members()
            .filter(|m| m.index != own)
            .filter(|m| raw_name(&m.credential).is_some_and(|n| identities.contains(&shown(home, &n))))
            .map(|m| m.index)
            .collect();
        if leaves.is_empty() {
            return Err(Error::Malformed("niemand davon ist im Gespräch".into()));
        }
        self.leave_out(conversation, &leaves, &[])
    }

    /// Removes one device – the leaf with this signature key (card da5cbfcb: a person signs out one of several devices; the
    /// identity is the user name, the same on all of them, so only the key tells them apart).
    pub fn remove_device(&mut self, conversation: &[u8], signature_key: &[u8]) -> Result<Vec<u8>, Error> {
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let own = group.own_leaf_index();
        let leaves: Vec<LeafNodeIndex> = group
            .members()
            .filter(|m| m.index != own && m.signature_key.as_slice() == signature_key)
            .map(|m| m.index)
            .collect();
        if leaves.is_empty() {
            return Err(Error::Malformed("dieses Gerät ist nicht im Gespräch".into()));
        }
        self.leave_out(conversation, &leaves, &[])
    }

    /// The prepared change holds: this device goes over to it.
    pub fn accept(&mut self, conversation: &[u8]) -> Result<(), Error> {
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        group.merge_pending_commit(&self.provider).map_err(mls)
    }

    /// Someone else was first: the prepared change is dropped, the state is as if it never was.
    pub fn withdraw(&mut self, conversation: &[u8]) -> Result<(), Error> {
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        group.clear_pending_commit(self.provider.storage()).map_err(mls)
    }

    /// Where the conversation stands, for the server's list of changes – with a prepared change also what follows it.
    pub fn turn(&self, conversation: &[u8]) -> Result<Turn, Error> {
        const LABEL: &str = "lichat ordnung";
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        let crypto = self.provider.crypto();
        let hash = |bytes: &[u8]| crypto.hash(HashType::Sha2_256, bytes).map_err(mls);
        let access = group.export_secret(crypto, LABEL, conversation, 32).map_err(mls)?;
        let next = match group.pending_commit() {
            Some(change) => Some(hash(&change.export_secret(crypto, LABEL, conversation, 32).map_err(mls)?)?),
            None => None,
        };
        Ok(Turn { list: hash(&[b"lichat-ordnung\0", conversation].concat())?, epoch: group.epoch().as_u64(), access, next })
    }

    /// This epoch's key for messages as sound (f0e9923d, koppler.rs), with the signature keys of the devices in it. An
    /// epoch that is over has none any more – the app keeps the last few.
    pub fn sound_key(&self, conversation: &[u8]) -> Result<(u64, Vec<u8>, Vec<Vec<u8>>), Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        let key = group.export_secret(self.provider.crypto(), "lichat koppler", conversation, 32).map_err(mls)?;
        Ok((group.epoch().as_u64(), key, group.members().map(|m| m.signature_key).collect()))
    }

    /// (conversation, epoch, whether it changes the group) of a packet – readable without the keys, like the group id.
    pub fn about(bytes: &[u8]) -> Result<(Vec<u8>, u64, bool), Error> {
        let message = MlsMessageIn::tls_deserialize_exact(bytes).map_err(|e| Error::Malformed(format!("{e:?}")))?;
        let protocol = message.try_into_protocol_message().map_err(|e| Error::Malformed(format!("{e:?}")))?;
        Ok((protocol.group_id().as_slice().to_vec(), protocol.epoch().as_u64(), protocol.content_type() == ContentType::Commit))
    }

    /// The signature keys of a person's devices in a conversation (to see which of their devices are in it).
    pub fn device_keys(&self, conversation: &[u8], identity: &str) -> Result<Vec<Vec<u8>>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        Ok(group
            .members()
            .filter(|m| raw_name(&m.credential).is_some_and(|n| shown(self.home.as_deref(), &n) == identity))
            .map(|m| m.signature_key.clone())
            .collect())
    }

    /// Which conversation a packet belongs to – readable without the keys (the group id is not encrypted), so a packet
    /// that cannot be decrypted is still shown in its conversation instead of vanishing (Michelle 09.10.).
    pub fn conversation_of(bytes: &[u8]) -> Result<Vec<u8>, Error> {
        let message = MlsMessageIn::tls_deserialize_exact(bytes).map_err(|e| Error::Malformed(format!("{e:?}")))?;
        let protocol = message.try_into_protocol_message().map_err(|e| Error::Malformed(format!("{e:?}")))?;
        Ok(protocol.group_id().as_slice().to_vec())
    }

    /// Handles one message from the mailbox (application message or commit of a conversation this device is in).
    pub fn receive(&mut self, bytes: &[u8]) -> Result<Received, Error> {
        let message = MlsMessageIn::tls_deserialize_exact(bytes).map_err(|e| Error::Malformed(format!("{e:?}")))?;
        let protocol = message.try_into_protocol_message().map_err(|e| Error::Malformed(format!("{e:?}")))?;
        let conversation = protocol.group_id().as_slice().to_vec();
        let group = self.conversations.get_mut(&conversation).ok_or(Error::UnknownConversation)?;
        let processed = group.process_message(&self.provider, protocol).map_err(mls)?;
        let before = processed.credential().clone();
        // Who is not in the conversation has no say in it: people come in by an invitation from inside only.
        let committer = if let Sender::Member(at) = processed.sender() { Some(*at) } else { None };
        let key = match processed.sender() {
            // nothing for one that has left since (its place may be somebody else's by now)
            Sender::Member(at) => group.members().find(|m| m.index == *at && m.credential == before).map(|m| m.signature_key).unwrap_or_default(),
            _ => return Err(Error::Rejected(String::new())),
        };
        let home = self.home.as_deref();
        let sender = raw_name(&before).map(|n| shown(home, &n)).unwrap_or_default();
        match processed.into_content() {
            ProcessedMessageContent::ApplicationMessage(message) => {
                Ok(Received::Message { conversation, sender, key, payload: message.into_bytes() })
            }
            ProcessedMessageContent::StagedCommitMessage(staged) => {
                // Names are checked with every change; MLS leaves that to the application. Only the address may come behind
                // the name (8cfc426b), and a device keeps its key.
                if let Some(leaf) = staged.update_path_leaf_node() {
                    let name = |c: &Credential| raw_name(c).ok_or_else(|| Error::Malformed("Name".into()));
                    let (was, is) = (name(&before)?, name(leaf.credential())?);
                    // a short name is one of my server: it gets this server's address or none
                    let ours = was == is || home.is_none() || shown(home, &is) == was;
                    if !same_person(was.as_bytes(), is.as_bytes()) || !ours || leaf.signature_key().as_slice() != key {
                        return Err(Error::Rejected(sender));
                    }
                }
                if !committer.is_some_and(|by| rollen::allowed(group, home, by, &staged)) {
                    return Err(Error::NotAllowed(sender));
                }
                let removed = staged.self_removed();
                if !removed {
                    let gone: Vec<LeafNodeIndex> = staged.remove_proposals().map(|p| p.remove_proposal().removed()).collect();
                    let new = staged.add_proposals().map(|p| raw_name(p.add_proposal().key_package().leaf_node().credential()))
                        .chain(staged.update_path_leaf_node().map(|l| raw_name(l.credential())))
                        .map(|name| name.filter(|n| is_name(n))).collect::<Option<Vec<_>>>().ok_or_else(|| Error::Rejected(sender.clone()))?;
                    let staying = group.members().filter(|m| !gone.contains(&m.index) && !(staged.update_path_leaf_node().is_some() && Some(m.index) == committer));
                    let names: Vec<String> = staying.filter_map(|m| raw_name(&m.credential)).chain(new).collect();
                    if mixed(home, &names) {
                        return Err(Error::Rejected(sender));
                    }
                }
                group.merge_staged_commit(&self.provider, *staged).map_err(mls)?;
                if removed {
                    let _ = group.delete(self.provider.storage());
                    self.conversations.remove(&conversation);
                    return Ok(Received::Removed { conversation, by: sender });
                }
                Ok(Received::Changed { conversation, by: sender, key })
            }
            // proposals on their own: no LiChat sends them
            _ => Err(Error::Rejected(sender)),
        }
    }

    /// The members' identities of a conversation (for the header „Erika, Bernd“).
    pub fn members(&self, conversation: &[u8]) -> Result<Vec<String>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        Ok(group
            .members()
            .filter_map(|m| raw_name(&m.credential))
            .map(|n| shown(self.home.as_deref(), &n))
            .collect())
    }

    /// Every device in a conversation as (user, identity key) – what I know about them from the group itself, not from the server.
    pub fn identities(&self, conversation: &[u8]) -> Result<Vec<(String, Vec<u8>)>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        Ok(group
            .members()
            .filter_map(|m| Some((shown(self.home.as_deref(), &raw_name(&m.credential)?), m.signature_key)))
            .collect())
    }

    /// The whole device – identity, keys, key packages not yet used, conversations – sealed with [key] (32 bytes from the
    /// Android Keystore / GNOME keyring, never stored next to the file). Only this goes to disk.
    pub fn save(&self, key: &[u8; 32]) -> Result<Vec<u8>, Error> {
        use aes_gcm::aead::{Aead, AeadCore, KeyInit, OsRng, Payload};
        let mut plain = Vec::new();
        put(&mut plain, self.identity.as_bytes());
        put(&mut plain, &self.signer.to_public_vec());   // the private key is in the storage (signer.store)
        let ids: Vec<&Vec<u8>> = self.conversations.keys().collect();
        plain.extend_from_slice(&(ids.len() as u32).to_be_bytes());
        for id in ids {
            put(&mut plain, id);
        }
        let values = self.provider.storage().values.read().map_err(mls)?;
        plain.extend_from_slice(&(values.len() as u32).to_be_bytes());
        for (k, v) in values.iter() {
            put(&mut plain, k);
            put(&mut plain, v);
        }
        // Last, so that an older LiChat still reads the rest.
        put(&mut plain, self.home.as_deref().unwrap_or_default().as_bytes());
        let cipher = aes_gcm::Aes256Gcm::new(key.into());
        let nonce = aes_gcm::Aes256Gcm::generate_nonce(&mut OsRng);
        let sealed = cipher.encrypt(&nonce, Payload { msg: &plain, aad: STATE_MAGIC }).map_err(mls)?;
        Ok([STATE_MAGIC, nonce.as_slice(), &sealed].concat())
    }

    /// The device [save] wrote. A wrong key or a changed byte: refused, nothing half-loaded.
    pub fn load(sealed: &[u8], key: &[u8; 32]) -> Result<Self, Error> {
        use aes_gcm::aead::{Aead, KeyInit, Payload};
        if sealed.len() < STATE_MAGIC.len() + 12 || &sealed[..STATE_MAGIC.len()] != STATE_MAGIC {
            return Err(Error::Malformed("kein LiChat-Zustand".into()));
        }
        let (nonce, body) = sealed[STATE_MAGIC.len()..].split_at(12);
        let plain = aes_gcm::Aes256Gcm::new(key.into())
            .decrypt(nonce.into(), Payload { msg: body, aad: STATE_MAGIC })
            .map_err(|_| Error::Malformed("falscher Schlüssel oder Datei verändert".into()))?;
        let mut input = plain.as_slice();
        let identity = String::from_utf8_lossy(take(&mut input)?).into_owned();
        let public = take(&mut input)?.to_vec();
        let count = |input: &mut &[u8]| -> Result<usize, Error> {
            if input.len() < 4 {
                return Err(Error::Malformed("Zustand beschädigt".into()));
            }
            let n = u32::from_be_bytes(input[..4].try_into().unwrap()) as usize;
            *input = &input[4..];
            Ok(n)
        };
        let mut ids = Vec::new();
        for _ in 0..count(&mut input)? {
            ids.push(take(&mut input)?.to_vec());
        }
        let provider = OpenMlsRustCrypto::default();
        {
            let mut values = provider.storage().values.write().map_err(mls)?;
            for _ in 0..count(&mut input)? {
                let k = take(&mut input)?.to_vec();
                let v = take(&mut input)?.to_vec();
                values.insert(k, v);
            }
        }
        let home = if input.is_empty() { None } else { Some(String::from_utf8_lossy(take(&mut input)?).into_owned()).filter(|h| is_address(h)) };
        let signer = SignatureKeyPair::read(provider.storage(), &public, CIPHERSUITE.signature_algorithm())
            .ok_or_else(|| Error::Malformed("Signaturschlüssel fehlt im Zustand".into()))?;
        let credential = CredentialWithKey {
            credential: BasicCredential::new(identity.as_bytes().to_vec()).into(),
            signature_key: signer.to_public_vec().into(),
        };
        let mut conversations = HashMap::new();
        for id in ids {
            let mut group = MlsGroup::load(provider.storage(), &GroupId::from_slice(&id))
                .map_err(mls)?
                .ok_or_else(|| Error::Malformed("Gespräch fehlt im Zustand".into()))?;
            // Groups from before 09.10. 09:47 kept no past epochs: a message crossing a change was lost (Michelle) –
            // they get the same policy as new ones.
            // (OpenMLS only resizes the store when the policy really differs.)
            group.set_configuration(provider.storage(), &Self::join_config()).map_err(mls)?;
            conversations.insert(id, group);
        }
        Ok(Self { home, provider, signer, credential, identity, conversations, inviter: Vec::new(), not_followed: Vec::new() })
    }

    /// The conversations this device is in.
    pub fn conversations(&self) -> Vec<Vec<u8>> {
        self.conversations.keys().cloned().collect()
    }

    /// The epoch authenticator: the same on every device of the conversation – compared, it shows nobody sits in between.
    pub fn safety_code(&self, conversation: &[u8]) -> Result<Vec<u8>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        Ok(group.epoch_authenticator().as_slice().to_vec())
    }
}

#[cfg(test)]
mod adresse_test;
