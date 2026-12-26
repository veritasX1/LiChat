//! The core for Android (Kotlin via uniffi): the same Device as for Python. One object, guarded by a mutex – the app
//! calls it from its service and its screens.

use std::sync::Mutex;

use crate::{Device as Core, Error, Received};

#[derive(Debug, uniffi::Error)]
pub enum CoreError {
    /// Bytes that are no MLS message / key package / welcome of ours, a broken state, a wrong key.
    Malformed { reason: String },
    InvalidKeyPackage { reason: String },
    UnknownConversation,
    /// MLS refused (wrong epoch, replay …).
    Refused { reason: String },
}

impl std::fmt::Display for CoreError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{self:?}")
    }
}

impl std::error::Error for CoreError {}

impl From<Error> for CoreError {
    fn from(error: Error) -> Self {
        match error {
            Error::Malformed(reason) => CoreError::Malformed { reason },
            Error::InvalidKeyPackage(reason) => CoreError::InvalidKeyPackage { reason },
            Error::UnknownConversation => CoreError::UnknownConversation,
            Error::Mls(reason) => CoreError::Refused { reason },
        }
    }
}

fn key(bytes: &[u8]) -> Result<[u8; 32], CoreError> {
    bytes.try_into().map_err(|_| CoreError::Malformed { reason: "Schlüssel muss 32 Bytes haben".into() })
}

#[derive(uniffi::Record)]
pub struct Started {
    pub conversation: Vec<u8>,
    pub welcome: Vec<u8>,
}

#[derive(uniffi::Record)]
pub struct Owner {
    pub identity: String,
    pub signature_key: Vec<u8>,
}

#[derive(uniffi::Enum)]
pub enum Incoming {
    Message { conversation: Vec<u8>, sender: String, payload: Vec<u8> },
    Changed { conversation: Vec<u8>, by: String },
    Removed { conversation: Vec<u8>, by: String },
}

/// Whose turn it is to change a group, see lib.rs.
#[derive(uniffi::Record)]
pub struct Turn {
    pub list: Vec<u8>,
    pub epoch: u64,
    pub access: Vec<u8>,
    pub next: Option<Vec<u8>>,
}

/// What a packet shows without the keys.
#[derive(uniffi::Record)]
pub struct About {
    pub conversation: Vec<u8>,
    pub epoch: u64,
    pub change: bool,
}

#[derive(uniffi::Object)]
pub struct Device {
    inner: Mutex<Core>,
}

impl Device {
    fn with<T>(&self, f: impl FnOnce(&mut Core) -> Result<T, Error>) -> Result<T, CoreError> {
        let mut inner = self.inner.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        f(&mut inner).map_err(CoreError::from)
    }
}

#[uniffi::export]
impl Device {
    #[uniffi::constructor]
    pub fn new(identity: String) -> Result<Self, CoreError> {
        Ok(Self { inner: Mutex::new(Core::new(&identity)?) })
    }

    #[uniffi::constructor]
    pub fn load(sealed: Vec<u8>, key_bytes: Vec<u8>) -> Result<Self, CoreError> {
        Ok(Self { inner: Mutex::new(Core::load(&sealed, &key(&key_bytes)?)?) })
    }

    pub fn save(&self, key_bytes: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        let key = key(&key_bytes)?;
        self.with(|d| d.save(&key))
    }

    pub fn identity(&self) -> String {
        self.inner.lock().unwrap_or_else(|p| p.into_inner()).identity().to_string()
    }

    pub fn identity_key(&self) -> Vec<u8> {
        self.inner.lock().unwrap_or_else(|p| p.into_inner()).identity_key()
    }

    pub fn key_packages(&self, count: u32) -> Result<Vec<Vec<u8>>, CoreError> {
        self.with(|d| d.key_packages(count as usize))
    }

    pub fn last_resort_key_package(&self) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.last_resort_key_package())
    }

    pub fn start_conversation(&self, key_packages: Vec<Vec<u8>>) -> Result<Started, CoreError> {
        self.with(|d| d.start_conversation(&key_packages)).map(|s| Started { conversation: s.conversation, welcome: s.welcome })
    }

    pub fn join(&self, welcome: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.join(&welcome))
    }

    pub fn encrypt(&self, conversation: Vec<u8>, payload: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.encrypt(&conversation, &payload))
    }

    pub fn update_keys(&self, conversation: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.update_keys(&conversation))
    }

    pub fn receive(&self, data: Vec<u8>) -> Result<Incoming, CoreError> {
        self.with(|d| d.receive(&data)).map(|r| match r {
            Received::Message { conversation, sender, payload } => Incoming::Message { conversation, sender, payload },
            Received::Changed { conversation, by } => Incoming::Changed { conversation, by },
            Received::Removed { conversation, by } => Incoming::Removed { conversation, by },
        })
    }

    /// -> Started { conversation: the commit for the members so far, welcome: for the new devices }
    pub fn add_members(&self, conversation: Vec<u8>, key_packages: Vec<Vec<u8>>) -> Result<Started, CoreError> {
        self.with(|d| d.add_members(&conversation, &key_packages)).map(|s| Started { conversation: s.conversation, welcome: s.welcome })
    }

    /// -> Started { conversation: the commit for everyone else, welcome: for those devices }
    pub fn take_in_again(&self, conversation: Vec<u8>, signature_keys: Vec<Vec<u8>>, key_packages: Vec<Vec<u8>>) -> Result<Started, CoreError> {
        self.with(|d| d.take_in_again(&conversation, &signature_keys, &key_packages)).map(|s| Started { conversation: s.conversation, welcome: s.welcome })
    }

    pub fn remove_members(&self, conversation: Vec<u8>, identities: Vec<String>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.remove_members(&conversation, &identities))
    }

    pub fn remove_device(&self, conversation: Vec<u8>, signature_key: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.remove_device(&conversation, &signature_key))
    }

    pub fn accept(&self, conversation: Vec<u8>) -> Result<(), CoreError> {
        self.with(|d| d.accept(&conversation))
    }

    pub fn withdraw(&self, conversation: Vec<u8>) -> Result<(), CoreError> {
        self.with(|d| d.withdraw(&conversation))
    }

    /// This epoch's key for messages as sound (koppler.rs).
    pub fn sound_key(&self, conversation: Vec<u8>) -> Result<TonEpoche, CoreError> {
        self.with(|d| d.sound_key(&conversation)).map(|(epoch, key, devices)| TonEpoche { epoch, key, devices })
    }

    pub fn turn(&self, conversation: Vec<u8>) -> Result<Turn, CoreError> {
        self.with(|d| d.turn(&conversation)).map(|t| Turn { list: t.list, epoch: t.epoch, access: t.access, next: t.next })
    }

    pub fn device_keys(&self, conversation: Vec<u8>, identity: String) -> Result<Vec<Vec<u8>>, CoreError> {
        self.with(|d| d.device_keys(&conversation, &identity))
    }

    pub fn members(&self, conversation: Vec<u8>) -> Result<Vec<String>, CoreError> {
        self.with(|d| d.members(&conversation))
    }

    /// One per device in the conversation.
    pub fn identities(&self, conversation: Vec<u8>) -> Result<Vec<Identity>, CoreError> {
        Ok(self.with(|d| d.identities(&conversation))?.into_iter().map(|(user, key)| Identity { user, key }).collect())
    }

    pub fn conversations(&self) -> Vec<Vec<u8>> {
        self.inner.lock().unwrap_or_else(|p| p.into_inner()).conversations()
    }

    pub fn safety_code(&self, conversation: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.safety_code(&conversation))
    }
}

#[derive(uniffi::Record)]
pub struct Identity {
    pub user: String,
    pub key: Vec<u8>,
}

/// The conversation a packet belongs to, without decrypting it (to show „konnte nicht entschlüsselt werden“ there).
#[uniffi::export]
pub fn conversation_of(packet: Vec<u8>) -> Result<Vec<u8>, CoreError> {
    Ok(Core::conversation_of(&packet)?)
}

#[uniffi::export]
pub fn about(packet: Vec<u8>) -> Result<About, CoreError> {
    let (conversation, epoch, change) = Core::about(&packet)?;
    Ok(About { conversation, epoch, change })
}

/// Whose a claimed key package is (signature checked) – compared with the directory before a conversation starts.
#[uniffi::export]
pub fn key_package_owner(key_package: Vec<u8>) -> Result<Owner, CoreError> {
    let (identity, signature_key) = Core::key_package_owner(&key_package)?;
    Ok(Owner { identity, signature_key })
}

/// A link as sound („Koppeln per Ton“, card 327fac86), see ton.rs.
#[derive(uniffi::Record)]
pub struct TonLink {
    pub art: u8,
    pub server: String,
    pub text: String,
    pub fp: Vec<u8>,
}

/// 16 bit mono at 48 kHz.
#[uniffi::export]
pub fn ton_senden(link: TonLink) -> Result<Vec<u8>, CoreError> {
    crate::ton::sound(&crate::ton::Link { art: link.art, server: link.server, text: link.text, fp: link.fp })
        .ok_or_else(|| CoreError::Malformed { reason: "Das lässt sich nicht als Ton senden".into() })
}

#[derive(uniffi::Object)]
pub struct TonEmpfaenger {
    inner: Mutex<crate::ton::Listener>,
}

#[uniffi::export]
impl TonEmpfaenger {
    #[uniffi::constructor]
    pub fn new() -> Result<Self, CoreError> {
        let inner = crate::ton::Listener::new().ok_or_else(|| CoreError::Malformed { reason: "Es wird schon gelauscht".into() })?;
        Ok(Self { inner: Mutex::new(inner) })
    }

    /// The next piece of the microphone (16 bit mono, 48 kHz): the link once one was heard.
    pub fn hoeren(&self, pcm: Vec<u8>) -> Option<TonLink> {
        let heard = self.inner.lock().unwrap_or_else(|e| e.into_inner()).hear(&pcm)?;
        Some(TonLink { art: heard.art, server: heard.server, text: heard.text, fp: heard.fp })
    }
}

/// One epoch of a conversation for messages as sound (koppler.rs).
#[derive(uniffi::Record)]
pub struct TonEpoche {
    pub epoch: u64,
    pub key: Vec<u8>,
    pub devices: Vec<Vec<u8>>,
}

#[derive(uniffi::Enum)]
pub enum Gehoert {
    /// A sound has begun, or is over (first of all, before what it said).
    Ton { an: bool },
    Teil { epoch: u64, device: Vec<u8>, counter: u16, have: u8, count: u8, last: bool },
    Nachricht { epoch: u64, device: Vec<u8>, counter: u16, payload: Vec<u8> },
    Antwort { epoch: u64, counter: u16, missing: u8 },
}

/// „Akustikkoppler“: one open screen. The epochs newest first.
#[derive(uniffi::Object)]
pub struct Koppler {
    inner: Mutex<(crate::koppler::Koppler, Option<crate::ton::Listener>, bool)>,
}

#[uniffi::export]
impl Koppler {
    #[uniffi::constructor]
    pub fn new(epochs: Vec<TonEpoche>, me: Vec<u8>) -> Result<Self, CoreError> {
        let epochs = epochs.into_iter().map(|e| crate::koppler::Epoch { epoch: e.epoch, key: e.key, devices: e.devices }).collect();
        let ear = crate::ton::Listener::new().ok_or_else(|| CoreError::Malformed { reason: "Es wird schon gelauscht".into() })?;
        Ok(Self { inner: Mutex::new((crate::koppler::Koppler::new(epochs, me), Some(ear), false)) })
    }

    /// For another carrier than sound (Bluetooth, light): only the packet functions work.
    #[uniffi::constructor]
    pub fn ohne_ton(epochs: Vec<TonEpoche>, me: Vec<u8>) -> Self {
        let epochs = epochs.into_iter().map(|e| crate::koppler::Epoch { epoch: e.epoch, key: e.key, devices: e.devices }).collect();
        Self { inner: Mutex::new((crate::koppler::Koppler::new(epochs, me), None, false)) }
    }

    /// The message's packets for any other carrier; the same counters, the same bytes.
    pub fn pakete(&self, counter: u16, payload: Vec<u8>) -> Result<Vec<Vec<u8>>, CoreError> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner()).0.parts(counter, &payload)
            .ok_or_else(|| CoreError::Malformed { reason: "Zu lang".into() })
    }

    pub fn antwort_paket(&self, epoch: u64, device: Vec<u8>, counter: u16, missing: u8) -> Option<Vec<u8>> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner()).0.answer(epoch, &device, counter, missing)
    }

    /// A packet that came in another way than by sound.
    pub fn empfangen(&self, packet: Vec<u8>) -> Option<Gehoert> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner()).0.hear(&packet).map(gehoert)
    }

    /// Where to meet by radio in this quarter of an hour, newest epoch first.
    pub fn treffpunkt(&self, slot: u64) -> Vec<Treffpunkt> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner()).0.meeting(slot).into_iter().map(|(epoch, id)| Treffpunkt { epoch, id }).collect()
    }

    pub fn epoche(&self) -> Option<u64> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner()).0.epoch()
    }

    /// The message's sounds, one per part; uses up as many counters.
    pub fn senden(&self, counter: u16, payload: Vec<u8>) -> Result<Vec<Vec<u8>>, CoreError> {
        let inner = self.inner.lock().unwrap_or_else(|e| e.into_inner());
        inner.0.parts(counter, &payload)
            .and_then(|parts| parts.iter().map(|p| crate::ton::tones(p)).collect())
            .ok_or_else(|| CoreError::Malformed { reason: "Zu lang für Töne".into() })
    }

    pub fn antwort(&self, epoch: u64, device: Vec<u8>, counter: u16, missing: u8) -> Option<Vec<u8>> {
        let inner = self.inner.lock().unwrap_or_else(|e| e.into_inner());
        inner.0.answer(epoch, &device, counter, missing).and_then(|p| crate::ton::tones(&p))
    }

    pub fn fehlt(&self, epoch: u64, device: Vec<u8>, counter: u16) -> Option<u8> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner()).0.missing(epoch, &device, counter)
    }

    pub fn hoeren(&self, pcm: Vec<u8>) -> Vec<Gehoert> {
        let mut inner = self.inner.lock().unwrap_or_else(|e| e.into_inner());
        let Some(ear) = inner.1.as_mut() else { return Vec::new() };
        let packets = ear.packets(&pcm);
        let now = ear.receiving();
        let edge = (now != inner.2).then_some(Gehoert::Ton { an: now });
        inner.2 = now;
        edge.into_iter().chain(packets.iter().filter_map(|p| inner.0.hear(p)).map(gehoert)).collect()
    }
}

#[derive(uniffi::Record)]
pub struct Treffpunkt {
    pub epoch: u64,
    pub id: Vec<u8>,
}

fn gehoert(heard: crate::koppler::Heard) -> Gehoert {
    use crate::koppler::Heard;
    match heard {
        Heard::Part { epoch, device, counter, have, count, last } => Gehoert::Teil { epoch, device, counter, have, count, last },
        Heard::Message { epoch, device, counter, payload } => Gehoert::Nachricht { epoch, device, counter, payload },
        Heard::Answer { epoch, counter, missing } => Gehoert::Antwort { epoch, counter, missing },
    }
}
