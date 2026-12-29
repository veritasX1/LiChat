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
    /// A change that is not taken over, see lib.rs: whose, or "" from outside.
    Rejected { by: String },
    /// The roles in that group do not allow it (rollen.rs): whose change.
    NotAllowed { by: String },
    /// Lists of devices, see lib.rs.
    Contradiction,
    Unvouched,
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
            Error::Rejected(by) => CoreError::Rejected { by },
            Error::NotAllowed(by) => CoreError::NotAllowed { by },
            Error::Contradiction => CoreError::Contradiction,
            Error::Unvouched => CoreError::Unvouched,
        }
    }
}

fn key(bytes: &[u8]) -> Result<[u8; 32], CoreError> {
    bytes.try_into().map_err(|_| CoreError::Malformed { reason: "Schlüssel muss 32 Bytes haben".into() })
}

/// A key package and whom it was asked for, „name@server“.
/// Who may change a group (rollen.rs).
#[derive(uniffi::Record)]
pub struct Roles {
    pub admins: Vec<String>,
    pub everybody_adds: bool,
    pub everybody_names: bool,
}

#[derive(uniffi::Record)]
pub struct AskedPackage {
    pub asked: String,
    pub key_package: Vec<u8>,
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
    Message { conversation: Vec<u8>, sender: String, key: Vec<u8>, payload: Vec<u8> },
    Changed { conversation: Vec<u8>, by: String, key: Vec<u8> },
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

    /// lib.rs, set_home: my server's address, fixed once set. Malformed for another one.
    pub fn set_home(&self, address: String) -> Result<(), CoreError> {
        self.with(|d| d.set_home(&address))
    }

    pub fn home(&self) -> Option<String> {
        self.inner.lock().unwrap_or_else(|p| p.into_inner()).home().map(str::to_string)
    }

    /// The devices that still have the short name in this conversation.
    pub fn without_address(&self, conversation: Vec<u8>) -> Result<Vec<Vec<u8>>, CoreError> {
        self.with(|d| d.without_address(&conversation))
    }

    pub fn knowing_addresses(&self, conversation: Vec<u8>) -> Result<Vec<Vec<u8>>, CoreError> {
        self.with(|d| d.knowing_addresses(&conversation))
    }

    /// The commit that gives this device its whole address there.
    pub fn take_address(&self, conversation: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.take_address(&conversation))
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

    /// The same with the whole address, for people on other servers.
    pub fn key_packages_for_others(&self, count: u32) -> Result<Vec<Vec<u8>>, CoreError> {
        self.with(|d| d.key_packages_for_others(count as usize))
    }

    pub fn last_resort_key_package_for_others(&self) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.last_resort_key_package_for_others())
    }

    /// startConversation and addMembers with people on other servers: each key package with the „name@server“ it was asked for.
    pub fn start_conversation_with_others(&self, key_packages: Vec<AskedPackage>) -> Result<Started, CoreError> {
        let asked: Vec<_> = key_packages.into_iter().map(|p| (p.asked, p.key_package)).collect();
        self.with(|d| d.start_conversation_with_others(&asked)).map(|s| Started { conversation: s.conversation, welcome: s.welcome })
    }

    pub fn add_others(&self, conversation: Vec<u8>, key_packages: Vec<AskedPackage>) -> Result<Started, CoreError> {
        let asked: Vec<_> = key_packages.into_iter().map(|p| (p.asked, p.key_package)).collect();
        self.with(|d| d.add_others(&conversation, &asked)).map(|s| Started { conversation: s.conversation, welcome: s.welcome })
    }

    pub fn join(&self, welcome: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.join(&welcome))
    }

    pub fn inviter(&self) -> Vec<u8> {
        self.inner.lock().unwrap_or_else(|p| p.into_inner()).inviter()
    }

    /// lib.rs, not_followed: which conversation the last join was about that said NotAllowed.
    pub fn not_followed(&self) -> Vec<u8> {
        self.inner.lock().unwrap_or_else(|p| p.into_inner()).not_followed()
    }

    pub fn encrypt(&self, conversation: Vec<u8>, payload: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.encrypt(&conversation, &payload))
    }

    pub fn update_keys(&self, conversation: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.update_keys(&conversation))
    }

    /// The next entry of my list of devices, signed: exactly [devices] from now on.
    pub fn sign_devices(&self, bekannt: Option<GeraeteStand>, devices: Vec<Vec<u8>>) -> Result<Vec<u8>, CoreError> {
        let known = bekannt.map(crate::geraete::Known::try_from).transpose()?;
        self.with(|d| d.sign_devices(known.as_ref(), &devices))
    }

    /// The same device without its conversations, saved with [key_bytes] – for the backup (sicherung.rs).
    pub fn save_bare(&self, key_bytes: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        let key = key(&key_bytes)?;
        self.with(|d| d.bare()?.save(&key))
    }

    /// This device, out of a backup, hands over to [new] (sicherung.rs): the signed packet.
    pub fn hand_over(&self, new: std::sync::Arc<Device>, time: u64) -> Result<Vec<u8>, CoreError> {
        // two locks, always in this order: [new] is known to nobody else yet
        self.with(|d| d.hand_over(&new.inner.lock().unwrap_or_else(|poisoned| poisoned.into_inner()), time))
    }

    /// The device that came back in place of the old one.
    pub fn replace_device(&self, conversation: Vec<u8>, old: Vec<u8>, key_package: Vec<u8>, packet: Vec<u8>) -> Result<Started, CoreError> {
        self.with(|d| d.replace_device(&conversation, &old, &key_package, &packet)).map(|s| Started { conversation: s.conversation, welcome: s.welcome })
    }

    /// None: everybody may do everything (rollen.rs).
    pub fn roles(&self, conversation: Vec<u8>) -> Result<Option<Roles>, CoreError> {
        self.with(|d| d.roles(&conversation)).map(|r| r.map(|r| Roles { admins: r.admins, everybody_adds: r.everybody_adds, everybody_names: r.everybody_names }))
    }

    pub fn knowing_roles(&self, conversation: Vec<u8>) -> Result<Vec<Vec<u8>>, CoreError> {
        self.with(|d| d.knowing_roles(&conversation))
    }

    pub fn key_package_knows_roles(&self, key_package: Vec<u8>) -> Result<bool, CoreError> {
        self.with(|d| d.key_package_knows_roles(&key_package))
    }

    pub fn renew_leaf(&self, conversation: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.renew_leaf(&conversation))
    }

    pub fn set_roles(&self, conversation: Vec<u8>, roles: Roles) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.set_roles(&conversation, &roles.admins, roles.everybody_adds, roles.everybody_names))
    }

    pub fn end_roles(&self, conversation: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.end_roles(&conversation))
    }

    pub fn join_request(&self, key: Vec<u8>, value: Vec<u8>, name: String) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.join_request(&key, &value, &name))
    }

    pub fn goodbye(&self, conversation: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.goodbye(&conversation))
    }

    pub fn goodbye_of(&self, conversation: Vec<u8>, goodbye: Vec<u8>) -> Result<Option<String>, CoreError> {
        self.with(|d| d.goodbye_of(&conversation, &goodbye))
    }

    pub fn take_out(&self, conversation: Vec<u8>, goodbye: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.take_out(&conversation, &goodbye))
    }

    pub fn receive(&self, data: Vec<u8>) -> Result<Incoming, CoreError> {
        self.with(|d| d.receive(&data)).map(|r| match r {
            Received::Message { conversation, sender, key, payload } => Incoming::Message { conversation, sender, key, payload },
            Received::Changed { conversation, by, key } => Incoming::Changed { conversation, by, key },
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
        self.with(|d| d.sound_key(&conversation)).map(|(epoch, key, devices)| TonEpoche { epoch, key, devices, gruppe: None })
    }

    /// [body] with this device's signature behind it, for a group's messages as sound.
    pub fn sound_sign(&self, conversation: Vec<u8>, epoch: u64, counter: u16, body: Vec<u8>) -> Result<Vec<u8>, CoreError> {
        self.with(|d| d.sound_sign(&conversation, epoch, counter, &body))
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

/// Large attachments through files (datei.rs).
#[derive(Debug, uniffi::Error)]
pub enum DateiError {
    Altered,
    Storage { reason: String },
}

impl std::fmt::Display for DateiError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{self:?}")
    }
}

impl std::error::Error for DateiError {}

impl From<crate::datei::FileError> for DateiError {
    fn from(e: crate::datei::FileError) -> Self {
        match e {
            crate::datei::FileError::Altered => DateiError::Altered,
            crate::datei::FileError::Storage(reason) => DateiError::Storage { reason },
        }
    }
}

fn exactly<const N: usize>(bytes: &[u8]) -> Result<[u8; N], DateiError> {
    bytes.try_into().map_err(|_| DateiError::Altered)
}

/// [source] sealed into [target]; the SHA-256 of the sealed file.
#[uniffi::export]
pub fn seal_file(source: String, target: String, key: Vec<u8>, nonce: Vec<u8>, aad: Vec<u8>) -> Result<Vec<u8>, DateiError> {
    Ok(crate::datei::seal(source.as_ref(), target.as_ref(), &exactly(&key)?, &exactly(&nonce)?, &aad)?)
}

/// [source] opened into [target], which stays only if the whole file is genuine; its size.
#[uniffi::export]
pub fn open_file(source: String, target: String, key: Vec<u8>, sha256: Vec<u8>, aad: Vec<u8>) -> Result<u64, DateiError> {
    Ok(crate::datei::open(source.as_ref(), target.as_ref(), &exactly(&key)?, &sha256, &aad)?)
}

/// The backup (sicherung.rs), into or out of a file the system has opened: [fd] is given away (detachFd) and closed here.
fn given(fd: i32) -> std::fs::File {
    use std::os::fd::FromRawFd;
    // SAFETY: the caller hands over a descriptor nobody else uses or closes any more.
    unsafe { std::fs::File::from_raw_fd(fd) }
}

#[derive(uniffi::Object)]
pub struct BackupWriter {
    inner: Mutex<Option<crate::sicherung::Writer>>,
}

fn over() -> crate::datei::FileError {
    crate::datei::FileError::Storage("fertig".into())
}

#[uniffi::export]
impl BackupWriter {
    #[uniffi::constructor]
    pub fn new(fd: i32, key: Vec<u8>, salt: Vec<u8>) -> Result<Self, DateiError> {
        let out = given(fd);
        Ok(Self { inner: Mutex::new(Some(crate::sicherung::Writer::new(out, &exactly(&key)?, &exactly(&salt)?)?)) })
    }

    pub fn add(&self, head: String, data: Vec<u8>) -> Result<(), DateiError> {
        Ok(self.inner.lock().unwrap().as_mut().ok_or_else(over)?.add(&head, &data)?)
    }

    pub fn add_file(&self, head: String, source: String) -> Result<(), DateiError> {
        Ok(self.inner.lock().unwrap().as_mut().ok_or_else(over)?.add_file(&head, source.as_ref())?)
    }

    pub fn finish(&self) -> Result<(), DateiError> {
        Ok(self.inner.lock().unwrap().take().ok_or_else(over)?.finish()?)
    }
}

#[derive(uniffi::Record)]
pub struct BackupPart {
    pub head: String,
    pub size: u64,
}

#[derive(uniffi::Object)]
pub struct BackupReader {
    inner: Mutex<crate::sicherung::Reader>,
}

#[uniffi::export]
impl BackupReader {
    /// Checks the whole file. Altered: not a backup, changed, or the wrong code.
    #[uniffi::constructor]
    pub fn new(fd: i32, key: Vec<u8>) -> Result<Self, DateiError> {
        let input = given(fd);
        Ok(Self { inner: Mutex::new(crate::sicherung::Reader::new(input, &exactly(&key)?)?) })
    }

    pub fn parts(&self) -> Vec<BackupPart> {
        self.inner.lock().unwrap().parts().into_iter().map(|(head, size)| BackupPart { head, size }).collect()
    }

    pub fn read(&self, part: u32) -> Result<Vec<u8>, DateiError> {
        Ok(self.inner.lock().unwrap().read(part as usize)?)
    }

    pub fn read_into(&self, part: u32, target: String) -> Result<(), DateiError> {
        Ok(self.inner.lock().unwrap().read_into(part as usize, target.as_ref())?)
    }
}

#[uniffi::export]
pub fn backup_code() -> Result<String, DateiError> {
    Ok(crate::sicherung::new_code()?)
}

#[uniffi::export]
pub fn backup_salt() -> Result<Vec<u8>, DateiError> {
    Ok(crate::sicherung::new_salt()?.to_vec())
}

#[uniffi::export]
pub fn backup_salt_of(fd: i32) -> Result<Vec<u8>, DateiError> {
    Ok(crate::sicherung::salt_of(&mut given(fd))?.to_vec())
}

#[uniffi::export]
pub fn backup_key(code: String, salt: Vec<u8>) -> Result<Vec<u8>, DateiError> {
    Ok(crate::sicherung::key_of(&code, &exactly(&salt)?)?.to_vec())
}

/// A device that came back out of a backup (sicherung.rs), its signature checked.
#[derive(uniffi::Record)]
pub struct Returned {
    pub old: Vec<u8>,
    pub new_key: Vec<u8>,
    pub time: u64,
    pub key_packages: Vec<Vec<u8>>,
}

#[uniffi::export]
pub fn check_return(bytes: Vec<u8>) -> Result<Returned, CoreError> {
    let r = crate::sicherung::check_return(&bytes)?;
    Ok(Returned { old: r.old, new_key: r.new, time: r.time, key_packages: r.packages })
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

/// What is known of a person's list of devices, see geraete.rs.
#[derive(uniffi::Record)]
pub struct GeraeteStand {
    pub account: Vec<u8>,
    pub number: u32,
    pub last: Vec<u8>,
    pub name: String,
    pub devices: Vec<Vec<u8>>,
}

impl TryFrom<GeraeteStand> for crate::geraete::Known {
    type Error = CoreError;
    fn try_from(k: GeraeteStand) -> Result<Self, CoreError> {
        Ok(Self { account: key(&k.account)?, number: k.number, last: key(&k.last)?, name: k.name, devices: k.devices })
    }
}

/// Entries of a person's list, checked: what is known then.
#[uniffi::export]
pub fn geraete_pruefen(name: String, bekannt: Option<GeraeteStand>, eintraege: Vec<Vec<u8>>, getroffen: Vec<Vec<u8>>) -> Result<GeraeteStand, CoreError> {
    let known = bekannt.map(crate::geraete::Known::try_from).transpose()?;
    let k = crate::geraete::check(&name, known.as_ref(), &eintraege, &getroffen)?;
    Ok(GeraeteStand { account: k.account.to_vec(), number: k.number, last: k.last.to_vec(), name: k.name, devices: k.devices })
}

/// Asking somebody on another server (anfrage.rs).
#[derive(uniffi::Record)]
pub struct RequestKey {
    pub private_key: Vec<u8>,
    pub public_key: Vec<u8>,
}

#[uniffi::export]
pub fn new_request_key() -> Result<RequestKey, CoreError> {
    let (private_key, public_key) = crate::anfrage::new_key()?;
    Ok(RequestKey { private_key, public_key })
}

#[uniffi::export]
pub fn seal_request(public_key: Vec<u8>, to: String, plain: Vec<u8>) -> Result<Vec<u8>, CoreError> {
    Ok(crate::anfrage::seal(&public_key, &to, &plain)?)
}

#[uniffi::export]
pub fn open_request(private_key: Vec<u8>, to: String, sealed: Vec<u8>) -> Result<Vec<u8>, CoreError> {
    Ok(crate::anfrage::open(&private_key, &to, &sealed)?)
}

/// Whose a claimed key package is (signature checked) – compared with the directory before a conversation starts.
#[uniffi::export]
pub fn key_package_owner(key_package: Vec<u8>) -> Result<Owner, CoreError> {
    let (identity, signature_key) = Core::key_package_owner(&key_package)?;
    Ok(Owner { identity, signature_key })
}

/// Whether the device a claimed key package belongs to can come into a conversation with addresses, see lib.rs.
/// „Take me in“ over a group's link (rollen.rs) → the device that asks.
#[uniffi::export]
pub fn join_request_by(request: Vec<u8>, key: Vec<u8>, value: Vec<u8>, name: String) -> Result<Vec<u8>, CoreError> {
    Ok(crate::rollen::join_request_by(&request, &key, &value, &name)?)
}

#[uniffi::export]
pub fn key_package_knows_addresses(key_package: Vec<u8>) -> Result<bool, CoreError> {
    Ok(Core::key_package_knows_addresses(&key_package)?)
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
    /// More than two people in it: the conversation.
    pub gruppe: Option<Vec<u8>>,
}

#[derive(uniffi::Enum)]
pub enum Gehoert {
    /// A sound has begun, or is over (first of all, before what it said).
    Ton { an: bool },
    Teil { epoch: u64, device: Vec<u8>, counter: u16, have: u8, count: u8, last: bool },
    Nachricht { epoch: u64, device: Vec<u8>, counter: u16, payload: Vec<u8> },
    Antwort { epoch: u64, device: Vec<u8>, counter: u16, missing: u8 },
}

/// „Akustikkoppler“: one open screen. The epochs newest first.
#[derive(uniffi::Object)]
pub struct Koppler {
    inner: Mutex<(crate::koppler::Koppler, Option<crate::ton::Listener>, bool)>,
}

/// Light (licht.rs): milliseconds of light and dark in turns, light first.
#[uniffi::export]
pub fn blitze(packet: Vec<u8>) -> Vec<u16> {
    crate::licht::flashes(&packet)
}

/// None: nothing in it that Morse knows.
#[uniffi::export]
pub fn morse(text: String) -> Option<Vec<u16>> {
    crate::licht::morse(&text)
}

/// Morse as a tone (morseton.rs): milliseconds of tone and silence.
#[uniffi::export]
pub fn morse_zeiten(text: String) -> Option<Vec<u16>> {
    crate::morseton::times(&text)
}

/// 16 bit mono at 48 kHz.
#[uniffi::export]
pub fn morse_klang(times: Vec<u16>) -> Vec<u8> {
    crate::morseton::sound(&times)
}

/// What came in at a „Rundruf“.
#[derive(uniffi::Enum)]
pub enum Gerufen {
    /// A sound has begun, or is over.
    Ton { an: bool },
    Ruf { text: String },
    /// Too many in this minute, left out.
    Zuviel,
}

/// „Rundruf“ (rundruf.rs): calls to everybody nearby, unencrypted.
#[derive(uniffi::Object)]
pub struct Rundruf {
    gate: Mutex<crate::rundruf::Gate>,
    ear: Option<Mutex<(crate::ton::Listener, bool)>>,
    since: std::time::Instant,
}

#[uniffi::export]
impl Rundruf {
    /// ton: with a microphone, only so many at a time.
    #[uniffi::constructor]
    pub fn new(ton: bool) -> Result<Self, CoreError> {
        let ear = if ton {
            Some(Mutex::new((crate::ton::Listener::new().ok_or_else(|| CoreError::Malformed { reason: "Es wird schon gelauscht".into() })?, false)))
        } else { None };
        Ok(Self { gate: Default::default(), ear, since: std::time::Instant::now() })
    }

    /// The packet; None: nothing to say, or too long.
    pub fn senden(&self, text: String, nummer: u32) -> Option<Vec<u8>> {
        let packet = crate::rundruf::pack(&text, nummer)?;
        self.gate.lock().unwrap_or_else(|e| e.into_inner()).mine(&packet);
        Some(packet)
    }

    /// The numbers read so far, and those a Rundruf before this one has read.
    pub fn gelesen(&self) -> Vec<u32> {
        self.gate.lock().unwrap_or_else(|e| e.into_inner()).numbers()
    }

    pub fn kennt(&self, nummern: Vec<u32>) {
        self.gate.lock().unwrap_or_else(|e| e.into_inner()).knows(&nummern)
    }

    pub fn nehmen(&self, paket: Vec<u8>) -> Option<Gerufen> {
        Some(match self.gate.lock().unwrap_or_else(|e| e.into_inner()).take(&paket, self.since.elapsed().as_millis() as u64)? {
            crate::rundruf::Taken::Call(text) => Gerufen::Ruf { text },
            crate::rundruf::Taken::Flood => Gerufen::Zuviel,
        })
    }

    /// The next piece of the microphone (16 bit mono, 48 kHz).
    pub fn hoeren(&self, pcm: Vec<u8>) -> Vec<Gerufen> {
        let Some(ear) = &self.ear else { return Vec::new() };
        let mut ear = ear.lock().unwrap_or_else(|e| e.into_inner());
        let packets = ear.0.packets(&pcm);
        let now = ear.0.receiving();
        let edge = (now != ear.1).then_some(Gerufen::Ton { an: now });
        ear.1 = now;
        edge.into_iter().chain(packets.into_iter().filter_map(|p| self.nehmen(p))).collect()
    }
}

/// Bytes of text in one call.
#[uniffi::export]
pub fn rundruf_platz() -> u32 {
    crate::rundruf::TEXT as u32
}

/// A call as sound, 16 bit mono at 48 kHz.
#[uniffi::export]
pub fn rundruf_klang(paket: Vec<u8>) -> Option<Vec<u8>> {
    crate::ton::tones(&paket)
}

/// What a Meshtastic radio has to say.
#[derive(uniffi::Enum)]
pub enum Funkmeldung {
    /// It has told everything about itself; without a region it must not send.
    Bereit { region: bool },
    Paket { daten: Vec<u8> },
    Gehoert,
    Fehler { grund: u32 },
}

/// A Meshtastic radio. zeile: over TCP, where messages need a frame; not over Bluetooth.
#[derive(uniffi::Object)]
pub struct Funkgeraet {
    radio: Mutex<crate::mesh::Radio>,
    zeile: bool,
}

impl Funkgeraet {
    fn out(&self, message: Vec<u8>) -> Vec<u8> {
        if self.zeile { crate::mesh::Radio::framed(&message) } else { message }
    }
}

#[uniffi::export]
impl Funkgeraet {
    #[uniffi::constructor]
    pub fn new(nonce: u32, zeile: bool) -> Self {
        Self { radio: Mutex::new(crate::mesh::Radio::new(nonce)), zeile }
    }

    pub fn hallo(&self) -> Vec<u8> {
        self.out(self.radio.lock().unwrap_or_else(|e| e.into_inner()).hello())
    }

    pub fn lebt(&self) -> Vec<u8> {
        self.out(crate::mesh::Radio::alive())
    }

    pub fn ende(&self) -> Vec<u8> {
        self.out(crate::mesh::Radio::bye())
    }

    /// None: too long for one packet.
    pub fn senden(&self, paket: Vec<u8>, nummer: u32) -> Option<Vec<u8>> {
        let message = self.radio.lock().unwrap_or_else(|e| e.into_inner()).send(&paket, nummer)?;
        Some(self.out(message))
    }

    pub fn gelesen(&self, daten: Vec<u8>) -> Vec<Funkmeldung> {
        use crate::mesh::Seen;
        let mut radio = self.radio.lock().unwrap_or_else(|e| e.into_inner());
        let seen = if self.zeile { radio.line(&daten) } else { radio.read(&daten).into_iter().collect() };
        seen.into_iter().map(|s| match s {
            Seen::Ready(region) => Funkmeldung::Bereit { region },
            Seen::Packet(daten) => Funkmeldung::Paket { daten },
            Seen::Heard => Funkmeldung::Gehoert,
            Seen::Failed(grund) => Funkmeldung::Fehler { grund },
        }).collect()
    }
}

/// Listens to the microphone's samples.
#[derive(uniffi::Object)]
pub struct MorseOhr(Mutex<crate::morseton::Ear>);

#[uniffi::export]
impl MorseOhr {
    #[uniffi::constructor]
    #[allow(clippy::new_without_default)]
    pub fn new() -> Self {
        Self(Mutex::new(crate::morseton::Ear::new()))
    }

    /// Licht: somebody sends, or no longer.
    pub fn hoeren(&self, pcm: Vec<u8>) -> Vec<Gesehen> {
        use crate::licht::Seen;
        self.0.lock().unwrap_or_else(|e| e.into_inner()).hear(&pcm).into_iter().filter_map(|s| match s {
            Seen::Light(on) => Some(Gesehen::Licht { an: on.is_some() }),
            Seen::Text(text) => Some(Gesehen::Text { text }),
            Seen::Packet(_) => None,
        }).collect()
    }
}

#[derive(uniffi::Enum)]
pub enum Gesehen {
    /// Something blinks, or no longer.
    Licht { an: bool },
    Text { text: String },
    /// A packet, the likeliest reading first – the core that takes it in decides.
    Paket { lesarten: Vec<Vec<u8>> },
}

/// What a camera sees; one picture after the other, always the same size.
#[derive(uniffi::Object)]
pub struct Auge(Mutex<crate::licht::Eye>);

#[uniffi::export]
impl Auge {
    #[uniffi::constructor]
    pub fn new(morse: bool) -> Self {
        Self(Mutex::new(crate::licht::Eye::new(morse, crate::licht::COLUMNS)))
    }

    /// What was measured since the last time, for looking into it.
    pub fn notizen(&self) -> Vec<String> {
        std::mem::take(&mut self.0.lock().unwrap_or_else(|e| e.into_inner()).notes)
    }

    /// [at]: milliseconds; [luma]: brightness, [stride] bytes a row.
    pub fn bild(&self, at: u64, luma: Vec<u8>, stride: u32, width: u32, height: u32) -> Vec<Gesehen> {
        use crate::licht::Seen;
        let cells = crate::licht::grid(&luma, stride as usize, width as usize, height as usize);
        self.0.lock().unwrap_or_else(|e| e.into_inner()).picture(at, &cells).into_iter().map(|s| match s {
            Seen::Light(cell) => Gesehen::Licht { an: cell.is_some() },
            Seen::Text(text) => Gesehen::Text { text },
            Seen::Packet(lesarten) => Gesehen::Paket { lesarten },
        }).collect()
    }
}

#[uniffi::export]
impl Koppler {
    #[uniffi::constructor]
    pub fn new(epochs: Vec<TonEpoche>, me: Vec<u8>) -> Result<Self, CoreError> {
        let epochs = epochs.into_iter().map(|e| crate::koppler::Epoch { epoch: e.epoch, key: e.key, devices: e.devices, group: e.gruppe }).collect();
        let ear = crate::ton::Listener::new().ok_or_else(|| CoreError::Malformed { reason: "Es wird schon gelauscht".into() })?;
        Ok(Self { inner: Mutex::new((crate::koppler::Koppler::new(epochs, me), Some(ear), false)) })
    }

    /// For another carrier than sound (Bluetooth, light): only the packet functions work.
    #[uniffi::constructor]
    pub fn ohne_ton(epochs: Vec<TonEpoche>, me: Vec<u8>) -> Self {
        let epochs = epochs.into_iter().map(|e| crate::koppler::Epoch { epoch: e.epoch, key: e.key, devices: e.devices, group: e.gruppe }).collect();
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
        Heard::Answer { epoch, device, counter, missing } => Gehoert::Antwort { epoch, device, counter, missing },
    }
}
